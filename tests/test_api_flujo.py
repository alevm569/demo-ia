"""Flujo completo por el API: 202 -> segundo plano -> GET -> resolve, con roles."""
import uuid

import pytest

CEDULA_MAL_VERIFICADOR = "1712345678"
CEDULA_EN_LISTA = "1700000001"
APROBAR = {"decision": "aprobar", "justificacion": "Verificado en agencia", "resuelto_por": "analista1"}


@pytest.fixture
def crear(client, headers):
    def _crear(**cambios):
        datos = {"nombre": "Ana Torres", "tipo_cliente": "personal", "tipo_cuenta": "ahorros",
                 "numero_id": "1712345675", **cambios}
        r = client.post("/onboarding", json=datos, headers=headers)
        assert r.status_code == 202, r.text
        return r.json()["onboarding_id"]
    return _crear


@pytest.fixture
def ver(client, headers_analista):
    def _ver(onboarding_id):
        r = client.get(f"/onboarding/{onboarding_id}", headers=headers_analista)
        assert r.status_code == 200, r.text
        return r.json()
    return _ver


# --- Cliente ----------------------------------------------------------------

def test_post_procesa_en_segundo_plano(crear, ver):
    # TestClient ejecuta las tareas en segundo plano antes de devolver el control.
    detalle = ver(crear())
    assert detalle["estado"] == "completado"
    assert detalle["respuesta_cliente"].startswith("Hola Ana Torres")
    assert "Cédula de identidad" in detalle["respuesta_cliente"]  # títulos del catálogo
    assert detalle["historial"][0]["evento"] == "recibido"
    assert detalle["historial"][-1]["evento"] == "completado"


def test_cliente_solo_ve_estado_y_mensaje(client, headers, crear):
    onboarding_id = crear(numero_id=CEDULA_EN_LISTA)
    cuerpo = client.get(f"/onboarding/{onboarding_id}", headers=headers).json()
    assert set(cuerpo) == {"onboarding_id", "estado", "respuesta_cliente", "creado_en", "actualizado_en"}
    assert cuerpo["estado"] == "en_revision_humana"
    assert "lista" not in str(cuerpo).lower()


def test_analista_ve_el_desglose(crear, ver):
    detalle = ver(crear(numero_id=CEDULA_EN_LISTA))
    assert detalle["escalamiento"]["detonante"]["regla"] == "lista_riesgos"


def test_get_requiere_api_key(client, crear):
    assert client.get(f"/onboarding/{crear()}").status_code == 401


def test_get_inexistente_404(client, headers):
    assert client.get(f"/onboarding/{uuid.uuid4()}", headers=headers).status_code == 404


def test_get_id_invalido_422(client, headers):
    assert client.get("/onboarding/no-es-uuid", headers=headers).status_code == 422


# --- Analista ---------------------------------------------------------------

def test_cliente_no_puede_resolver_403(client, headers, crear):
    onboarding_id = crear(numero_id=CEDULA_MAL_VERIFICADOR)
    r = client.post(f"/onboarding/{onboarding_id}/resolve", headers=headers, json=APROBAR)
    assert r.status_code == 403


def test_listar_pendientes(client, headers, headers_analista, crear):
    a = crear(numero_id=CEDULA_MAL_VERIFICADOR)
    crear()  # completado: no aparece
    b = crear(numero_id=CEDULA_EN_LISTA)
    assert client.get("/onboarding", headers=headers).status_code == 403
    casos = client.get("/onboarding", headers=headers_analista).json()
    assert [c["onboarding_id"] for c in casos] == [a, b]
    assert casos[0]["paso"] == "identidad" and "digito_verificador" in casos[0]["motivo"]


def test_resolver_aprobar_continua(client, headers_analista, crear, ver):
    onboarding_id = crear(numero_id=CEDULA_MAL_VERIFICADOR)
    assert ver(onboarding_id)["estado"] == "en_revision_humana"
    r = client.post(f"/onboarding/{onboarding_id}/resolve", headers=headers_analista, json=APROBAR)
    assert r.status_code == 202
    assert r.json()["detalle"] == "Decisión registrada; el proceso continúa"
    assert ver(onboarding_id)["estado"] == "completado"


def test_resolver_rechazar_cierra(client, headers_analista, crear, ver):
    onboarding_id = crear(numero_id=CEDULA_EN_LISTA)
    r = client.post(f"/onboarding/{onboarding_id}/resolve", headers=headers_analista, json={
        "decision": "rechazar", "justificacion": "Coincidencia confirmada", "resuelto_por": "analista1",
        "respuesta_cliente": "Acércate a una agencia <b>por favor</b>",
    })
    assert r.status_code == 202
    assert r.json()["estado"] == "rechazado"
    assert ver(onboarding_id)["respuesta_cliente"] == "Acércate a una agencia por favor"  # texto limpio


def test_resolver_caso_no_escalado_409(client, headers_analista, crear):
    r = client.post(f"/onboarding/{crear()}/resolve", headers=headers_analista, json=APROBAR)
    assert r.status_code == 409


def test_resolver_inexistente_404(client, headers_analista):
    r = client.post(f"/onboarding/{uuid.uuid4()}/resolve", headers=headers_analista, json=APROBAR)
    assert r.status_code == 404


def test_resolver_valida_body(client, headers_analista, crear):
    onboarding_id = crear(numero_id=CEDULA_MAL_VERIFICADOR)
    r = client.post(f"/onboarding/{onboarding_id}/resolve", headers=headers_analista, json={
        "decision": "auto", "justificacion": "", "resuelto_por": "a",
    })
    assert r.status_code == 422
    assert {e["loc"][-1] for e in r.json()["detail"]} == {"decision", "justificacion", "resuelto_por"}


# --- Límites ----------------------------------------------------------------

def test_get_tiene_su_propio_limite_de_60(client, headers, crear):
    onboarding_id = crear()  # 1 POST: no consume el límite de consultas
    for _ in range(60):
        assert client.get(f"/onboarding/{onboarding_id}", headers=headers).status_code == 200
    assert client.get(f"/onboarding/{onboarding_id}", headers=headers).status_code == 429
    # Crear sigue disponible: son límites separados.
    crear()
