"""Integración Supabase: configuración, sincronización idempotente, Storage protegido y Voice Notes.

Usa un cliente falso en memoria: las pruebas nunca llaman a la red ni a un proyecto real."""
from __future__ import annotations

import hashlib
import json

import pytest

from app.integrations.supabase import client as sb
from app.integrations.supabase import sync as sb_sync
from app.models import Run
from app.database.session import SessionLocal

SECRET = "sb_secret_" + "x" * 30
URL = "https://abcdefghijklmnopqrst.supabase.co"


class FakeClient(sb.SupabaseClient):
    def __init__(self) -> None:
        super().__init__(URL, SECRET)
        self.tables: dict[str, dict[str, dict]] = {}
        self.calls: list[str] = []
        self.files: dict[str, bytes] = {}

    def upsert(self, table, rows, on_conflict="id"):
        json.dumps(rows, allow_nan=False)            # PostgREST rechaza NaN: deben llegar limpios
        self.calls.append(table)
        keys = on_conflict.split(",")
        store = self.tables.setdefault(table, {})
        for r in rows:
            store[",".join(str(r[k]) for k in keys)] = {**store.get(",".join(str(r[k]) for k in keys), {}), **r}
        return len(rows)

    def insert(self, table, row):
        self.tables.setdefault(table, {})[str(len(self.tables.get(table, {})))] = row
        return row

    def select(self, table, params=None):
        rows = list(self.tables.get(table, {}).values())
        for k, v in (params or {}).items():
            if isinstance(v, str) and v.startswith("eq."):
                rows = [r for r in rows if str(r.get(k)) == v[3:]]
        return rows

    def ping(self):
        return {"ok": True}

    def storage_upload(self, bucket, path, data, content_type):
        self.files[f"{bucket}/{path}"] = data

    def storage_signed_url(self, bucket, path, expires_in=600):
        return f"{URL}/storage/v1/object/sign/{bucket}/{path}?token=t"


@pytest.fixture
def fake(monkeypatch):
    f = FakeClient()
    monkeypatch.setattr(sb, "get_client", lambda: f)
    return f


def test_config_check_rejects_publishable_and_bad_url():
    assert not sb.check_config("", "").configured
    ok = sb.check_config(URL, SECRET)
    assert ok.valid and ok.key_kind == "secreta" and ok.host.endswith(".supabase.co")
    pub = sb.check_config(URL, "sb_publishable_abc")
    assert not pub.valid and any("PUBLICABLE" in p for p in pub.problems)
    assert not sb.check_config("https://evil.example.com", SECRET).valid


def test_legacy_jwt_role_detection():
    import base64

    def jwt(role):
        body = base64.urlsafe_b64encode(json.dumps({"role": role}).encode()).decode().rstrip("=")
        return f"eyJhbGciOiJIUzI1NiJ9.{body}.firma"
    assert sb.key_kind(jwt("service_role")) == "service_role_heredada"
    assert sb.key_kind(jwt("anon")) == "publicable"


def test_client_never_leaks_key():
    c = sb.SupabaseClient(URL, SECRET)
    assert SECRET not in repr(c)
    assert SECRET not in c._clean(f"error con {SECRET}")


def test_status_unconfigured_and_sync_503(client, admin_h, analyst_h, monkeypatch):
    monkeypatch.setattr(sb, "get_client", lambda: None)
    st = client.get("/api/supabase/status", headers=analyst_h).json()
    assert st["conectado"] is False and "tablas" in st and SECRET not in json.dumps(st)
    assert client.post("/api/supabase/sync", headers=admin_h, json={}).status_code == 503


def test_only_admin_can_sync(client, analyst_h, reader_h, fake):
    assert client.post("/api/supabase/sync", headers=analyst_h, json={}).status_code == 403
    assert client.get("/api/supabase/status", headers=reader_h).status_code == 403


def test_full_sync_is_ordered_idempotent_and_private(client, admin_h, analyst_h, fake):
    raw = b"punto,latitud,longitud,valor\nA,-9.5,-77.5,1\n"
    rec = client.post("/api/neurodata/upload", headers=analyst_h, data={"source_name": "Sync prueba", "is_simulated": "false"},
                      files={"file": ("sync.csv", raw)}).json()
    with SessionLocal() as db:   # una ejecución con métricas (incluido un NaN que no debe viajar)
        db.add(Run(run_type="entrenamiento", module_key="neurotraining", status="ok",
                   result_summary={"metrics": {"f1": 0.71, "cv": {"auc": 0.8}, "malo": float("nan"), "nota": "x"}}))
        db.commit()

    r = client.post("/api/supabase/sync", headers=admin_h, json={})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["total"] > 0 and out["tables"]["profiles"] >= 3
    # orden de claves foráneas: perfiles antes que registros y auditoría al final
    order = [t for i, t in enumerate(fake.calls) if t not in fake.calls[:i]]
    assert order.index("profiles") < order.index("data_records") < order.index("audit_logs")
    # sin contraseñas ni tokens
    for p in fake.tables["profiles"].values():
        assert "password_hash" not in p
    assert rec["id"] in fake.tables["data_records"]
    assert any(v["data_record_id"] == rec["id"] for v in fake.tables["dataset_versions"].values())
    names = {m["name"] for m in fake.tables["run_metrics"].values()}
    assert {"f1", "cv.auc"} <= names and "malo" not in names and "nota" not in names

    sizes = {t: len(v) for t, v in fake.tables.items() if t != "sync_log"}
    assert client.post("/api/supabase/sync", headers=admin_h, json={}).status_code == 200
    resized = {t: len(v) for t, v in fake.tables.items() if t != "sync_log"}
    assert resized["data_records"] == sizes["data_records"]          # idempotente: no duplica
    assert len(fake.tables["sync_log"]) == 2


def test_sync_rejects_unknown_table(client, admin_h, fake):
    assert client.post("/api/supabase/sync", headers=admin_h, json={"tables": ["users"]}).status_code == 422


def test_storage_refuses_unreviewed_license(client, analyst_h, fake):
    rec = client.post("/api/neurodata/upload", headers=analyst_h,
                      data={"source_name": "Licencia sin revisar", "is_simulated": "false"},
                      files={"file": ("x.csv", b"a,b\n1,2\n")}).json()
    r = client.post(f"/api/supabase/storage/data-records/{rec['id']}", headers=analyst_h)
    assert r.status_code == 409 and "no está revisada" in r.json()["detail"]
    assert not fake.files


def test_storage_uploads_reviewed_file_and_signs(client, analyst_h, fake):
    raw = b"a,b\n3,4\n"
    rec = client.post("/api/neurodata/upload", headers=analyst_h,
                      data={"source_name": "Licencia abierta revisada", "source_license": "CC BY 4.0",
                            "is_simulated": "false"}, files={"file": ("ok.csv", raw)}).json()
    from app.models import DataRecord
    with SessionLocal() as db:
        db.get(DataRecord, rec["id"]).source.terms_reviewed = True
        db.commit()
    r = client.post(f"/api/supabase/storage/data-records/{rec['id']}", headers=analyst_h)
    assert r.status_code == 200, r.text
    art = r.json()
    assert art["bucket"] == "datasets" and art["sha256"] == hashlib.sha256(raw).hexdigest()
    assert fake.files[f"datasets/{art['path']}"] == raw
    s = client.post("/api/supabase/storage/signed-url", headers=analyst_h,
                    json={"bucket": "datasets", "path": art["path"]})
    assert s.status_code == 200 and "token=" in s.json()["url"]
    bad = client.post("/api/supabase/storage/signed-url", headers=analyst_h, json={"bucket": "datasets", "path": "otro/x.csv"})
    assert bad.status_code == 404


def test_voice_notes_consent_and_ownership(client, reader_h, analyst_h, admin_h):
    assert client.post("/api/voice-notes", headers=reader_h,
                       json={"body": "x", "transcript": "texto", "transcript_consent": False}).status_code == 422
    assert client.post("/api/voice-notes", headers=reader_h, json={"title": "  "}).status_code == 422
    n = client.post("/api/voice-notes", headers=reader_h,
                    json={"title": "Campo", "body": "Grieta nueva", "transcript": "grieta", "transcript_consent": True,
                          "linked_type": "event", "linked_id": "a" * 32})
    assert n.status_code == 201, n.text
    nid = n.json()["id"]
    assert client.get(f"/api/voice-notes/{nid}", headers=analyst_h).status_code == 404   # nota ajena
    assert client.get(f"/api/voice-notes/{nid}", headers=admin_h).status_code == 200
    assert any(x["id"] == nid for x in client.get("/api/voice-notes", headers=reader_h).json())
    assert not any(x["id"] == nid for x in client.get("/api/voice-notes", headers=analyst_h).json())


def test_neurocore_overview_lists_integration(client, analyst_h):
    o = client.get("/api/neurocore/overview", headers=analyst_h).json()
    assert "supabase" in o["integraciones"]


def test_sync_specs_cover_all_remote_tables():
    remote = {"profiles", "sources", "territories", "coordinates", "data_records", "dataset_versions", "sensors",
              "measurements", "events", "alerts", "alert_followups", "ai_models", "runs", "run_metrics", "predictions",
              "sv_experiments", "sv_evaluations", "sv_approvals", "sim_scenarios", "reports", "voice_notes", "audit_logs"}
    assert set(sb_sync.TABLES) == remote
