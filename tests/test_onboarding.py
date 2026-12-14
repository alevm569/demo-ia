import pytest

from app.core.rate_limit import limitador_onboarding


def _errores(respuesta):
    return {e["loc"][-1]: e["msg"] for e in respuesta.json()["detail"]}


# --- Health / seguridad ---------------------------------------------------

def test_health_no_requiere_key(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_sin_api_key_401(client, solicitud_valida):
    r = client.post("/onboarding", json=solicitud_valida)
    assert r.status_code == 401


def test_api_key_incorrecta_401(client, solicitud_valida):
    r = client.post("/onboarding", json=solicitud_valida, headers={"X-API-Key": "mala"})
    assert r.status_code == 401


def test_servidor_sin_api_key_configurada_503(client, solicitud_valida, headers, monkeypatch):
    for variable in ("API_KEY", "API_KEY_ANALISTA", "API_KEY_SUPERVISOR"):
        monkeypatch.delenv(variable)
    r = client.post("/onboarding", json=solicitud_valida, headers=headers)
    assert r.status_code == 503


# --- Casos válidos --------------------------------------------------------

ANALISTA = {"X-API-Key": "clave-analista"}


def _crear_y_obtener(client, solicitud, headers):
    r = client.post("/onboarding", json=solicitud, headers=headers)
    assert r.status_code == 202, r.text
    return client.get(f"/onboarding/{r.json()['onboarding_id']}", headers=ANALISTA).json()


def test_solicitud_valida(client, solicitud_valida, headers):
    r = client.post("/onboarding", json=solicitud_valida, headers=headers)
    assert r.status_code == 202
    assert r.json()["estado"] == "recibido"
    detalle = client.get(f"/onboarding/{r.json()['onboarding_id']}", headers=ANALISTA).json()
    assert detalle["datos"] == {**solicitud_valida, "tipo_documento": "cedula"}


def test_mensaje_es_opcional(client, solicitud_valida, headers):
    del solicitud_valida["mensaje"]
    assert _crear_y_obtener(client, solicitud_valida, headers)["datos"]["mensaje"] == ""


def test_limpia_textos_y_cedula(client, solicitud_valida, headers):
    solicitud_valida.update(
        nombre="  María   José<b> </b>Peña#1 ",
        numero_id=" 171234567-5 ",
        mensaje="Hola\n\n  <i>quiero</i>   una cuenta",
    )
    datos = _crear_y_obtener(client, solicitud_valida, headers)["datos"]
    assert datos["nombre"] == "María José Peña"
    assert datos["numero_id"] == "1712345675"
    assert datos["mensaje"] == "Hola quiero una cuenta"


# --- Casos inválidos (422) ------------------------------------------------

@pytest.mark.parametrize(
    ("cambio", "campo"),
    [
        ({"numero_id": "12345"}, "numero_id"),
        ({"numero_id": "17123A5678"}, "numero_id"),
        ({"tipo_documento": "ruc"}, "tipo_documento"),
        ({"tipo_cliente": "gobierno"}, "tipo_cliente"),
        ({"tipo_cuenta": "plazo"}, "tipo_cuenta"),
        ({"nombre": "%%1"}, "nombre"),
        ({"nombre": "A" * 101}, "nombre"),
        ({"mensaje": "x" * 501}, "mensaje"),
        ({"estado": "aprobado"}, "estado"),
    ],
)
def test_solicitud_invalida(client, solicitud_valida, headers, cambio, campo):
    r = client.post("/onboarding", json={**solicitud_valida, **cambio}, headers=headers)
    assert r.status_code == 422
    assert campo in _errores(r)


@pytest.mark.parametrize("campo", ["nombre", "tipo_cliente", "tipo_cuenta", "numero_id"])
def test_campo_obligatorio(client, solicitud_valida, headers, campo):
    del solicitud_valida[campo]
    r = client.post("/onboarding", json=solicitud_valida, headers=headers)
    assert r.status_code == 422
    assert campo in _errores(r)


# --- Rate limit -----------------------------------------------------------

def test_rate_limit_15_por_minuto(client, solicitud_valida, headers):
    assert limitador_onboarding.limite == 15
    for _ in range(15):
        assert client.post("/onboarding", json=solicitud_valida, headers=headers).status_code == 202
    r = client.post("/onboarding", json=solicitud_valida, headers=headers)
    assert r.status_code == 429
    assert "Retry-After" in r.headers


def test_rate_limit_cuenta_intentos_sin_key(client, solicitud_valida):
    for _ in range(15):
        client.post("/onboarding", json=solicitud_valida)
    assert client.post("/onboarding", json=solicitud_valida).status_code == 429
