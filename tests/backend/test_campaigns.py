"""Experiment Manager: campañas planificadas, secuenciales, con límites por perfil, pausa/reanudación y comparación."""
from __future__ import annotations

import random

import pytest

from app.core import hardware
from app.database.session import SessionLocal
from app.models import Run
from app.models.campaign import ExperimentCampaign
from app.modules.neurotraining import campaigns as cmp


def _csv(n: int = 140) -> bytes:
    rnd = random.Random(3)
    rows = ["x1,x2,x3,lat,lon,clase"]
    for i in range(n):
        x1, x2, x3 = rnd.random(), rnd.random(), rnd.random()
        lat, lon = -9.5 + rnd.random() * 0.4, -77.6 + rnd.random() * 0.4
        clase = "si" if x1 + 0.3 * x2 + rnd.random() * 0.4 > 0.9 else "no"
        rows.append(f"{x1:.4f},{x2:.4f},{x3:.4f},{lat:.5f},{lon:.5f},{clase}")
    return ("\n".join(rows) + "\n").encode()


@pytest.fixture(scope="module")
def lab(client, analyst_h):
    assert client.post("/api/lab/settings", headers=analyst_h, json={"research_mode": True}).status_code == 200
    rec = client.post("/api/neurodata/upload", headers=analyst_h, data={"source_name": "Campaña prueba", "is_simulated": "true"},
                      files={"file": ("campana.csv", _csv())}).json()
    assert rec["validation_status"] == "valido", rec
    return rec["id"]


def _body(ds, **kw):
    b = {"nombre": "Prueba", "dataset_id": ds, "tarea": "clasificacion", "objetivo": "clase", "variables": ["x1", "x2", "x3"],
         "algoritmos": ["random_forest", "regresion_logistica"], "divisiones": ["aleatorio", "espacial"],
         "n_semillas": 2, "ablacion": True}
    return {**b, **kw}


def test_expand_dedups_and_caps():
    plan = cmp.expand("clasificacion", ["a", "b"], {"algorithms": ["random_forest", "random_forest", "xx"], "n_seeds": 2,
                                                    "ablation": True})
    assert len(plan) == 1 * 1 * 3 * 2                 # algoritmo repetido e inválido descartados
    with pytest.raises(cmp.CampaignError):
        cmp.expand("clasificacion", ["a"], {"algorithms": ["random_forest", "regresion_logistica"], "seeds": list(range(600))})


def test_create_validates_and_never_runs(client, analyst_h, lab):
    bad = client.post("/api/lab/campaigns", headers=analyst_h, json=_body(lab, objetivo="no_existe"))
    assert bad.status_code == 422
    c = client.post("/api/lab/campaigns", headers=analyst_h, json=_body(lab)).json()
    assert c["total"] == 2 * 2 * 4 * 2 and c["estado"] == "borrador" and c["hechos"] == 0
    assert "SIMULADO" in c["notas"]
    with SessionLocal() as db:                         # crear no ejecuta ningún experimento
        assert not [r for r in db.query(Run).filter(Run.run_type == "experimento").all()
                    if (r.parameters or {}).get("campaign_id") == c["id"]]


def test_profile_limit_blocks_big_campaigns_on_light_pc(client, analyst_h, lab, monkeypatch):
    monkeypatch.setattr(hardware, "memory_bytes", lambda: (4 * hardware.GB, 1 * hardware.GB))   # equipo de 4 GB
    c = client.post("/api/lab/campaigns", headers=analyst_h, json=_body(lab)).json()           # 32 experimentos
    r = client.post(f"/api/lab/campaigns/{c['id']}/action", headers=analyst_h, json={"accion": "iniciar"})
    assert r.status_code == 409 and "equipo principal" in r.json()["detail"]


def test_sequential_run_pause_resume_and_compare(client, analyst_h, lab, monkeypatch):
    monkeypatch.setattr(cmp, "ensure_worker", lambda: None)    # en la prueba el trabajador se ejecuta a mano
    c = client.post("/api/lab/campaigns", headers=analyst_h, json=_body(lab, n_semillas=1)).json()   # 16
    assert client.post(f"/api/lab/campaigns/{c['id']}/action", headers=analyst_h, json={"accion": "iniciar"}).json()["estado"] == "en_cola"
    cmp.run_campaign(c["id"], max_steps=5)
    d = client.get(f"/api/lab/campaigns/{c['id']}", headers=analyst_h).json()
    assert d["hechos"] + d["fallidos"] == 5 and d["siguiente"] == 5 and d["estado"] == "ejecutando"
    assert client.post(f"/api/lab/campaigns/{c['id']}/action", headers=analyst_h, json={"accion": "pausar"}).json()["estado"] == "pausada"
    cmp.run_campaign(c["id"])                                   # pausada: no avanza
    assert client.get(f"/api/lab/campaigns/{c['id']}", headers=analyst_h).json()["siguiente"] == 5
    client.post(f"/api/lab/campaigns/{c['id']}/action", headers=analyst_h, json={"accion": "reanudar"})
    cmp.run_campaign(c["id"])
    d = client.get(f"/api/lab/campaigns/{c['id']}", headers=analyst_h).json()
    assert d["estado"] == "completada" and d["hechos"] + d["fallidos"] == 16
    comp = d["comparacion"]
    assert comp["metrica"] == "f1_macro" and comp["filas"] and "validación científica" in comp["nota"]
    with SessionLocal() as db:
        runs = [r for r in db.query(Run).filter(Run.run_type == "experimento").all()
                if (r.parameters or {}).get("campaign_id") == c["id"]]
        assert len(runs) == 16 and all(r.status in ("ok", "error") for r in runs)   # cada experimento es un Run


def test_cancel_and_permissions(client, analyst_h, reader_h, lab):
    c = client.post("/api/lab/campaigns", headers=analyst_h, json=_body(lab, n_semillas=1)).json()
    assert client.post(f"/api/lab/campaigns/{c['id']}/action", headers=analyst_h, json={"accion": "cancelar"}).json()["estado"] == "cancelada"
    assert client.post(f"/api/lab/campaigns/{c['id']}/action", headers=analyst_h, json={"accion": "iniciar"}).status_code == 409
    assert client.get("/api/lab/campaigns", headers=reader_h).status_code == 403
    with SessionLocal() as db:
        assert db.get(ExperimentCampaign, c["id"]).status == "cancelada"
