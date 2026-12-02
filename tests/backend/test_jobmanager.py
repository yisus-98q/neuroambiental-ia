"""Job Manager: cola persistente, sin duplicados, recuperación tras reinicio y campañas sin experimentos repetidos."""
from __future__ import annotations

from app.core import jobmanager
from app.database.session import SessionLocal
from app.models import Run
from app.models.campaign import ExperimentCampaign
from app.models.job import Job
from tests.backend.test_campaigns import _body, lab  # noqa: F401  (fixture del conjunto de datos de campañas)
from tests.backend.test_training import _csv, _model, _upload


def _train_body(ds):
    return {"dataset_record_id": ds, "task": "clasificacion", "target": "clase", "features": ["pendiente", "lluvia"],
            "algorithm": "random_forest", "seed": 7}


def test_training_runs_in_backend_and_survives_frontend(client, analyst_h, reader_h):
    ds = _upload(client, analyst_h, "job.csv", _csv(), "true")
    mid = _model(client, analyst_h)
    r = client.post(f"/api/jobs/entrenamiento/{mid}", headers=analyst_h, json=_train_body(ds))
    assert r.status_code == 202 and r.json()["estado"] == "queued" and r.json()["nuevo"] is True
    jid = r.json()["id"]
    # «Recargar la página»: otro cliente/usuario consulta el mismo trabajo, que sigue en la BD.
    again = client.post(f"/api/jobs/entrenamiento/{mid}", headers=analyst_h, json=_train_body(ds)).json()
    assert again["id"] == jid and again["nuevo"] is False                       # no se duplica
    assert client.get(f"/api/jobs/{jid}", headers=reader_h).json()["estado"] == "queued"
    assert jobmanager.run_pending() >= 1
    j = client.get(f"/api/jobs/{jid}", headers=reader_h).json()
    assert j["estado"] == "completed" and j["progreso"] == 1.0 and j["resultado"]["run_id"]
    assert j["resultado"]["estado_modelo"] == "entrenado" and "duracion_s" in j["recursos"]
    est = client.get("/api/jobs/estado", headers=reader_h).json()
    assert est["por_estado"]["completed"] >= 1 and est["en_cola"] == 0


def test_recovery_after_restart(client, analyst_h):
    jobmanager.register("prueba_no_reanudable", lambda db, job, ctx: {"ok": 1}, resumable=False, pausable=False)
    with SessionLocal() as db:
        a = Job(kind="entrenamiento", status="running", config={}, log=[])            # reanudable
        b = Job(kind="prueba_no_reanudable", status="running", config={}, log=[])
        db.add_all([a, b])
        db.commit()
        out = jobmanager.recover(db)
        db.refresh(a), db.refresh(b)
        assert out == {"reanudados": 1, "interrumpidos": 1}
        assert a.status == "queued" and "recuperado" in a.log[-1]["m"]
        assert b.status == "interrupted" and b.error
        # El de entrenamiento no tiene modelo: falla con el error registrado, no se marca completado.
        jobmanager.run_one(db, a)
        assert a.status == "failed" and "ya no existen" in a.error


def test_job_without_result_is_not_completed():
    jobmanager.register("prueba_vacia", lambda db, job, ctx: {}, resumable=False, pausable=False)
    with SessionLocal() as db:
        job, _ = jobmanager.submit(db, "prueba_vacia", config={})
        jobmanager.run_one(db, job)
        assert job.status == "failed" and "verificable" in job.error


def test_queue_actions_and_priority(client, analyst_h, reader_h):
    seen = []
    jobmanager.register("prueba_orden", lambda db, job, ctx: seen.append(job.config["n"]) or {"n": job.config["n"]},
                        resumable=False, pausable=False)
    with SessionLocal() as db:
        lo, _ = jobmanager.submit(db, "prueba_orden", config={"n": "baja"}, priority=1)
        hi, _ = jobmanager.submit(db, "prueba_orden", config={"n": "alta"}, priority=9)
        mid, _ = jobmanager.submit(db, "prueba_orden", config={"n": "pausada"}, priority=5)
        ids = lo.id, hi.id, mid.id
    assert client.post(f"/api/jobs/{ids[2]}/accion", headers=reader_h, json={"accion": "pausar"}).status_code == 403
    assert client.post(f"/api/jobs/{ids[2]}/accion", headers=analyst_h, json={"accion": "pausar"}).json()["estado"] == "paused"
    jobmanager.run_pending()
    assert seen[:2] == ["alta", "baja"] and "pausada" not in seen                 # prioridad y pausa respetadas
    assert client.post(f"/api/jobs/{ids[2]}/accion", headers=analyst_h, json={"accion": "cancelar"}).json()["estado"] == "cancelled"
    assert client.post(f"/api/jobs/{ids[2]}/accion", headers=analyst_h, json={"accion": "reanudar"}).status_code == 409


def test_campaign_job_resumes_without_duplicates(client, analyst_h, lab):  # noqa: F811
    c = client.post("/api/lab/campaigns", headers=analyst_h, json=_body(lab, n_semillas=1)).json()   # 16
    r = client.post(f"/api/lab/campaigns/{c['id']}/action", headers=analyst_h, json={"accion": "iniciar"}).json()
    jid = r["trabajo_id"]
    with SessionLocal() as db:
        from app.modules.neurotraining import campaigns as cmp
        camp = db.get(ExperimentCampaign, c["id"])
        cmp.run_campaign(c["id"], max_steps=4)            # avanza 4 experimentos…
        db.refresh(camp)
        # …y el servidor «se cae» a mitad del quinto: Run huérfano y trabajo en «running».
        db.add(Run(run_type="experimento", module_key="neurotraining", status="en_proceso",
                   parameters={"campaign_id": c["id"], "index": camp.next_index}))
        job = db.get(Job, jid)
        job.status = "running"
        db.commit()
        assert jobmanager.recover(db)["reanudados"] == 1
    # La lista de campañas ya no la pausa: tiene un trabajo activo que la retomará.
    assert [x for x in client.get("/api/lab/campaigns", headers=analyst_h).json() if x["id"] == c["id"]][0]["estado"] == "ejecutando"
    jobmanager.run_pending()
    with SessionLocal() as db:
        job = db.get(Job, jid)
        assert job.status == "completed" and job.result["experimentos"] == 16
        runs = [x for x in db.query(Run).filter(Run.run_type == "experimento").all()
                if (x.parameters or {}).get("campaign_id") == c["id"]]
        finished = [x for x in runs if not (x.result_summary or {}).get("interrumpido")]
        assert len(finished) == 16 and len({x.parameters["index"] for x in finished}) == 16   # ninguno repetido
        assert sum(1 for x in runs if (x.result_summary or {}).get("interrumpido")) == 1
