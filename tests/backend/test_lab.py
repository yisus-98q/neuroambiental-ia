"""Modo Analítica e Investigación + NEURO LAB: el permiso lo decide el servidor, no el interruptor."""
from __future__ import annotations

LAB_ROUTES = ("/api/lab/overview", "/api/lab/models", "/api/lab/runs", "/api/lab/notebooks", "/api/lab/hardware")


def _set(client, h, on):
    return client.post("/api/lab/settings", headers=h, json={"research_mode": on})


def test_reader_cannot_enable_and_lab_is_closed(client, reader_h):
    st = client.get("/api/lab/settings", headers=reader_h).json()
    assert st["puede_activar"] is False and st["research_mode"] is False
    assert _set(client, reader_h, True).status_code == 403
    for path in LAB_ROUTES:
        assert client.get(path, headers=reader_h).status_code == 403, path


def test_analyst_needs_mode_on(client, analyst_h):
    _set(client, analyst_h, False)
    r = client.get("/api/lab/overview", headers=analyst_h)
    assert r.status_code == 403 and "Active el Modo" in r.json()["detail"]
    assert _set(client, analyst_h, True).json()["research_mode"] is True
    for path in LAB_ROUTES:
        assert client.get(path, headers=analyst_h).status_code == 200, path
    o = client.get("/api/lab/overview", headers=analyst_h).json()
    assert {"datasets", "ejecuciones", "modelos", "validacion", "errores"} <= set(o)
    assert o["datasets"]["total"] == o["datasets"]["reales"] + o["datasets"]["simulados"]
    # desactivar cierra el acceso sin borrar nada
    _set(client, analyst_h, False)
    assert client.get("/api/lab/overview", headers=analyst_h).status_code == 403


def test_mode_changes_are_audited(client, analyst_h, admin_h):
    _set(client, analyst_h, True)
    ops = client.get("/api/neurocore/operations?limit=20", headers=admin_h).json()
    assert any(o["action"] == "modo_investigacion" for o in ops)


def test_admin_manages_users_but_cannot_grant_to_reader(client, admin_h, analyst_h):
    users = {u["username"]: u for u in client.get("/api/lab/settings/users", headers=admin_h).json()}
    assert users["lector"]["puede_activar"] is False
    assert client.post(f"/api/lab/settings/users/{users['lector']['id']}", headers=admin_h,
                       json={"research_mode": True}).status_code == 422
    assert client.post(f"/api/lab/settings/users/{users['analista']['id']}", headers=admin_h,
                       json={"research_mode": False}).status_code == 200
    assert client.get("/api/lab/settings", headers=analyst_h).json()["research_mode"] is False
    assert client.get("/api/lab/settings/users", headers=analyst_h).status_code == 403


def test_hardware_does_not_assume_gpu(client, admin_h):
    _set(client, admin_h, True)
    hw = client.get("/api/lab/hardware", headers=admin_h).json()
    assert hw["gpu"] is None and hw["disco_libre_gb"] >= 0
