"""Registro SQLite del NEURO ROCK LAB.

Tablas: campaign, experiment, fold, event_log. El registro es la fuente de verdad
para reanudar: un experimento solo pasa a `completado` después de escribir su
artefacto y sus métricas en una transacción.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .experiment_config import ExperimentConfig

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS campaign (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    config_hash TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'planificada',
    plan_path TEXT,
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS experiment (
    id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaign(id) ON DELETE CASCADE,
    block TEXT NOT NULL,
    target TEXT NOT NULL,
    dataset_version TEXT NOT NULL,
    features_json TEXT NOT NULL,
    algorithm TEXT NOT NULL,
    hyperparameters_json TEXT NOT NULL,
    seed INTEGER NOT NULL,
    validation_json TEXT NOT NULL,
    balance TEXT NOT NULL,
    scenario TEXT NOT NULL,
    is_synthetic INTEGER NOT NULL DEFAULT 0,
    config_hash TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'planificado',
    metrics_json TEXT,
    resources_json TEXT,
    error TEXT,
    artifact_path TEXT,
    artifact_sha256 TEXT,
    started_at TEXT,
    finished_at TEXT,
    notes TEXT DEFAULT '',
    UNIQUE(campaign_id, config_hash)
);

CREATE TABLE IF NOT EXISTS fold (
    experiment_id TEXT NOT NULL REFERENCES experiment(id) ON DELETE CASCADE,
    fold_index INTEGER NOT NULL,
    n_train INTEGER NOT NULL,
    n_test INTEGER NOT NULL,
    n_events_train INTEGER NOT NULL,
    n_events_test INTEGER NOT NULL,
    metrics_json TEXT NOT NULL,
    test_hash TEXT NOT NULL,
    PRIMARY KEY (experiment_id, fold_index)
);

CREATE TABLE IF NOT EXISTS event_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id TEXT NOT NULL,
    ts TEXT NOT NULL,
    event TEXT NOT NULL,
    detail_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_experiment_campaign_status ON experiment(campaign_id, status);
CREATE INDEX IF NOT EXISTS idx_experiment_block ON experiment(campaign_id, block);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ExperimentRegistry:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # ------------------------------------------------------------------ campañas
    def create_campaign(self, campaign_id: str, name: str, config_hash: str, plan_path: str = "",
                        notes: str = "", replace: bool = False) -> dict:
        row = self.get_campaign(campaign_id)
        if row:
            if replace:
                counts = self.counts(campaign_id)
                done = counts.get("completado", 0) + counts.get("fallido", 0)
                if done:
                    raise ValueError("La campaña ya tiene resultados; no se reconstruye sin borrarlos a mano.")
                self.conn.execute("DELETE FROM fold WHERE experiment_id IN "
                                  "(SELECT id FROM experiment WHERE campaign_id=?)", (campaign_id,))
                self.conn.execute("DELETE FROM experiment WHERE campaign_id=?", (campaign_id,))
                self.conn.execute("DELETE FROM event_log WHERE campaign_id=?", (campaign_id,))
                self.conn.execute("DELETE FROM campaign WHERE id=?", (campaign_id,))
                self.conn.commit()
            else:
                return row
        now = _now()
        self.conn.execute(
            "INSERT INTO campaign(id, name, config_hash, status, plan_path, notes, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (campaign_id, name, config_hash, "planificada", plan_path, notes, now, now))
        self.conn.commit()
        self.log(campaign_id, "campana_creada", {"plan_path": plan_path})
        return self.get_campaign(campaign_id)

    def get_campaign(self, campaign_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM campaign WHERE id=?", (campaign_id,)).fetchone()
        return dict(row) if row else None

    def update_campaign(self, campaign_id: str, status: str | None = None, plan_path: str | None = None) -> None:
        fields, values = ["updated_at=?"], [_now()]
        if status:
            fields.append("status=?")
            values.append(status)
        if plan_path:
            fields.append("plan_path=?")
            values.append(plan_path)
        values.append(campaign_id)
        self.conn.execute(f"UPDATE campaign SET {', '.join(fields)} WHERE id=?", values)
        self.conn.commit()

    def add_experiments(self, campaign_id: str, configs: list[ExperimentConfig]) -> int:
        rows = [(c.id, campaign_id, c.block, c.target, c.dataset_version, json.dumps(list(c.features)),
                 c.algorithm, json.dumps(c.hyperparameters, ensure_ascii=False, sort_keys=True), c.seed,
                 json.dumps(c.validation.as_dict()), c.balance, c.scenario, int(c.is_synthetic), c.config_hash,
                 c.notes) for c in configs]
        before = self.conn.total_changes
        self.conn.executemany(
            "INSERT OR IGNORE INTO experiment(id, campaign_id, block, target, dataset_version, features_json, "
            "algorithm, hyperparameters_json, seed, validation_json, balance, scenario, is_synthetic, "
            "config_hash, notes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        self.conn.commit()
        inserted = self.conn.total_changes - before
        self.log(campaign_id, "plan_guardado", {"insertados": inserted, "solicitados": len(configs)})
        return inserted

    def counts(self, campaign_id: str) -> dict:
        rows = self.conn.execute("SELECT status, COUNT(*) n FROM experiment WHERE campaign_id=? GROUP BY status",
                                 (campaign_id,)).fetchall()
        return {r["status"]: r["n"] for r in rows}

    def log(self, campaign_id: str, event: str, detail: dict | None = None) -> None:
        self.conn.execute("INSERT INTO event_log(campaign_id, ts, event, detail_json) VALUES (?,?,?,?)",
                          (campaign_id, _now(), event, json.dumps(detail or {}, ensure_ascii=False)))
        self.conn.commit()

    # --------------------------------------------------------------- experimentos
    @staticmethod
    def _row(row: sqlite3.Row | None) -> dict | None:
        if row is None:
            return None
        out = dict(row)
        for key in ("features_json", "hyperparameters_json", "validation_json", "metrics_json", "resources_json"):
            if key in out and out[key]:
                try:
                    out[key.replace("_json", "")] = json.loads(out[key])
                except (TypeError, ValueError):
                    out[key.replace("_json", "")] = None
        return out

    def get_experiment(self, experiment_id: str) -> dict | None:
        return self._row(self.conn.execute("SELECT * FROM experiment WHERE id=?", (experiment_id,)).fetchone())

    def list_experiments(self, campaign_id: str, status: str | None = None, blocks: tuple[str, ...] | None = None,
                         limit: int | None = None, order: str = "id") -> list[dict]:
        sql = "SELECT * FROM experiment WHERE campaign_id=?"
        values: list = [campaign_id]
        if status:
            sql += " AND status=?"
            values.append(status)
        if blocks:
            sql += f" AND block IN ({','.join('?' for _ in blocks)})"
            values.extend(blocks)
        sql += f" ORDER BY {order}"
        if limit:
            sql += " LIMIT ?"
            values.append(limit)
        return [self._row(r) for r in self.conn.execute(sql, values).fetchall()]

    def claim(self, experiment_id: str) -> bool:
        cur = self.conn.execute(
            "UPDATE experiment SET status='en_proceso', started_at=?, error=NULL WHERE id=? "
            "AND status IN ('planificado','interrumpido')", (_now(), experiment_id))
        self.conn.commit()
        return cur.rowcount == 1

    def finish(self, experiment_id: str, status: str, metrics: dict | None = None, resources: dict | None = None,
               error: str | None = None, artifact_path: str | None = None, artifact_sha256: str | None = None,
               folds: list[dict] | None = None) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE experiment SET status=?, metrics_json=?, resources_json=?, error=?, artifact_path=?, "
                "artifact_sha256=?, finished_at=? WHERE id=?",
                (status, json.dumps(metrics, ensure_ascii=False) if metrics is not None else None,
                 json.dumps(resources, ensure_ascii=False) if resources is not None else None,
                 error, artifact_path, artifact_sha256, _now(), experiment_id))
            if folds:
                self.conn.executemany(
                    "INSERT OR REPLACE INTO fold(experiment_id, fold_index, n_train, n_test, n_events_train, "
                    "n_events_test, metrics_json, test_hash) VALUES (?,?,?,?,?,?,?,?)",
                    [(experiment_id, f["fold"], f["n_train"], f["n_test"], f["n_events_train"], f["n_events_test"],
                      json.dumps(f, ensure_ascii=False), f.get("test_hash", "")) for f in folds])

    def folds(self, experiment_id: str) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM fold WHERE experiment_id=? ORDER BY fold_index",
                                 (experiment_id,)).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            item["metrics"] = json.loads(item.pop("metrics_json"))
            out.append(item)
        return out

    def recover_stale(self, campaign_id: str) -> int:
        cur = self.conn.execute(
            "UPDATE experiment SET status='interrumpido', error=COALESCE(error, 'Proceso interrumpido') "
            "WHERE campaign_id=? AND status='en_proceso'", (campaign_id,))
        self.conn.commit()
        if cur.rowcount:
            self.log(campaign_id, "recuperacion_interrumpidos", {"n": cur.rowcount})
        return cur.rowcount

    def retry_failed(self, campaign_id: str) -> int:
        cur = self.conn.execute(
            "UPDATE experiment SET status='planificado', error=NULL WHERE campaign_id=? AND status='fallido'",
            (campaign_id,))
        self.conn.commit()
        return cur.rowcount

    def events(self, campaign_id: str, limit: int = 200) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM event_log WHERE campaign_id=? ORDER BY id DESC LIMIT ?",
                                 (campaign_id, limit)).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            item["detail"] = json.loads(item.pop("detail_json") or "{}")
            out.append(item)
        return out
