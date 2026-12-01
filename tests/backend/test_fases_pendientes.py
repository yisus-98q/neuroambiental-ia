"""Training Core por dominio, Dataset Lab (licencias) y NEURO MEMORY del agente."""
from __future__ import annotations


def _research(client, h):
    assert client.post("/api/lab/settings", headers=h, json={"research_mode": True}).status_code == 200


def test_domains_are_templates_with_spatial_guidance(client, analyst_h):
    _research(client, analyst_h)
    ds = {d["clave"]: d for d in client.get("/api/lab/domains", headers=analyst_h).json()}
    assert {"rockfall", "landslide", "huayco", "environmental", "water", "vision"} <= set(ds)
    assert ds["rockfall"]["divisiones"][0] == "espacial" and ds["rockfall"]["limitaciones"]


def test_dataset_registry_and_license_review(client, analyst_h, admin_h):
    _research(client, analyst_h)
    _research(client, admin_h)
    client.post("/api/neurodata/upload", headers=analyst_h, data={"source_name": "Licencia por revisar", "is_simulated": "false"},
                files={"file": ("lic.csv", b"a,b\n1,2\n")})
    reg = client.get("/api/lab/datasets", headers=analyst_h).json()
    src = next(s for s in reg["fuentes"] if s["nombre"] == "Licencia por revisar")
    assert src["terminos_revisados"] is False and any(d["fuente"] == "Licencia por revisar" for d in reg["datasets"])
    assert client.post(f"/api/lab/sources/{src['id']}/license", headers=analyst_h,
                       json={"licencia": "CC BY 4.0", "terminos_revisados": True}).status_code == 403
    ok = client.post(f"/api/lab/sources/{src['id']}/license", headers=admin_h,
                     json={"licencia": "CC BY 4.0", "terminos_revisados": True, "notas": "Revisado en la web oficial"}).json()
    assert ok["terminos_revisados"] is True
    ops = client.get("/api/neurocore/operations?limit=20", headers=admin_h).json()
    assert any(o["action"] == "licencia_revisar" for o in ops)


def test_campaign_records_domain(client, analyst_h):
    _research(client, analyst_h)
    rows = "\n".join(f"{i % 7},{(i * 3) % 5},{'si' if i % 2 else 'no'}" for i in range(80))
    rec = client.post("/api/neurodata/upload", headers=analyst_h, data={"source_name": "Dominio", "is_simulated": "true"},
                      files={"file": ("d.csv", ("x1,x2,clase\n" + rows + "\n").encode())}).json()
    c = client.post("/api/lab/campaigns", headers=analyst_h, json={"dominio": "rockfall", "nombre": "Dom", "dataset_id": rec["id"],
                    "tarea": "clasificacion", "objetivo": "clase", "variables": ["x1", "x2"], "algoritmos": ["random_forest"],
                    "divisiones": ["aleatorio"], "n_semillas": 1}).json()
    assert c["espacio"]["domain"] == "rockfall"


def test_memory_remember_list_forget_with_confirmation(client, analyst_h, reader_h):
    r = client.post("/api/neurovoice/agent", headers=analyst_h, json={"message": "recuerda que la zona de estudio es Huaraz"}).json()
    assert r["pasos"][0]["herramienta"] == "recordar" and "Lo recordaré" in r["reply"]
    mem = client.get("/api/neurovoice/agent/memory", headers=analyst_h).json()
    assert any("Huaraz" in m["texto"] for m in mem)
    assert client.get("/api/neurovoice/agent/memory", headers=reader_h).json() == [] or \
        not any("Huaraz" in m["texto"] for m in client.get("/api/neurovoice/agent/memory", headers=reader_h).json())
    q = client.post("/api/neurovoice/agent", headers=analyst_h, json={"message": "¿qué recuerdas?"}).json()
    assert "Huaraz" in q["reply"]
    f = client.post("/api/neurovoice/agent", headers=analyst_h, json={"message": "olvida lo de Huaraz"}).json()
    assert f["estado"] == "WAITING_CONFIRMATION"                     # borrar exige confirmación
    client.post("/api/neurovoice/agent/confirm", headers=analyst_h, json={"id": f["pendiente"]["id"]})
    assert not any("Huaraz" in m["texto"] for m in client.get("/api/neurovoice/agent/memory", headers=analyst_h).json())


def test_memory_refuses_secrets_and_is_private(client, analyst_h, reader_h):
    r = client.post("/api/neurovoice/agent", headers=analyst_h, json={"message": "recuerda que la clave secreta es sb_secret_abc"}).json()
    assert "No guardo claves" in r["reply"]
    client.post("/api/neurovoice/agent", headers=analyst_h, json={"message": "recuerda que uso la división espacial"})
    mid = client.get("/api/neurovoice/agent/memory", headers=analyst_h).json()[0]["id"]
    assert client.post(f"/api/neurovoice/agent/memory/{mid}/delete", headers=reader_h).status_code == 404
    assert client.post(f"/api/neurovoice/agent/memory/{mid}/delete", headers=analyst_h).json()["ok"] is True


def test_voice_note_audio_requires_consent_owner_and_stays_local(client, analyst_h, reader_h, monkeypatch):
    n = client.post("/api/voice-notes", headers=analyst_h, json={"title": "Campo", "body": "Grabación de prueba"}).json()
    audio = b"\x1aE\xdf\xa3" + b"0" * 2000          # cabecera WebM + contenido
    files = {"file": ("nota.webm", audio, "audio/webm")}
    assert client.post(f"/api/voice-notes/{n['id']}/audio", headers=analyst_h, data={"consent": "false"}, files=files).status_code == 422
    assert client.post(f"/api/voice-notes/{n['id']}/audio", headers=reader_h, data={"consent": "true"}, files=files).status_code == 404
    bad = client.post(f"/api/voice-notes/{n['id']}/audio", headers=analyst_h, data={"consent": "true"},
                      files={"file": ("x.exe", b"MZ", "application/octet-stream")})
    assert bad.status_code == 415
    ok = client.post(f"/api/voice-notes/{n['id']}/audio", headers=analyst_h, data={"consent": "true"}, files=files).json()
    assert ok["audio"] is True and ok["audio_bytes"] == len(audio) and len(ok["audio_sha256"]) == 64
    got = client.get(f"/api/voice-notes/{n['id']}/audio", headers=analyst_h)
    assert got.status_code == 200 and got.content == audio
    assert client.get(f"/api/voice-notes/{n['id']}/audio", headers=reader_h).status_code == 404
    # la sincronización con Supabase nunca envía el audio ni su ruta
    from app.integrations.supabase import sync as sb_sync
    from app.database.session import SessionLocal
    spec = next(s for s in sb_sync.SPECS if s.remote == "voice_notes")
    with SessionLocal() as db:
        rows = list(spec.rows(db))
    assert rows and all("audio_path" not in r and "audio_sha256" not in r for r in rows)
