import pytest

from app.orquestador.estados import Decision
from app.orquestador.orquestador import Orquestador

FIRMA = {"paso": "identidad", "detonante": "digito_verificador", "nivel_riesgo": None,
         "tipo_cliente": "personal", "tipo_cuenta": "ahorros"}


@pytest.fixture
def con_precedentes(session):
    orq = Orquestador(session)
    for _ in range(5):
        ob = orq.iniciar({"nombre": "Juan", "tipo_cliente": "personal", "tipo_cuenta": "ahorros",
                          "tipo_documento": "cedula", "numero_id": "1712345678", "mensaje": ""})
        orq.resolver(ob.id, Decision.aprobar, "ok", "analista1")


@pytest.mark.parametrize("clave", ["headers", "headers_analista"])
def test_solo_supervisor(client, request, clave):
    assert client.get("/politicas", headers=request.getfixturevalue(clave)).status_code == 403


def test_flujo_de_politicas(client, headers_supervisor, con_precedentes):
    candidatas = client.get("/politicas/candidatas", headers=headers_supervisor).json()
    assert candidatas[0]["firma"] == FIRMA and candidatas[0]["habilitable"] is True

    r = client.post("/politicas", headers=headers_supervisor, json={**FIRMA, "habilitada_por": "supervisor1"})
    assert r.status_code == 201, r.text
    politica = r.json()
    assert politica["activa"] is True and politica["decision"] == "aprobar"

    listado = client.get("/politicas", headers=headers_supervisor).json()
    assert [p["id"] for p in listado] == [politica["id"]]

    r = client.post(f"/politicas/{politica['id']}/desactivar", headers=headers_supervisor,
                    json={"motivo": "Cambio normativo", "desactivada_por": "supervisor1"})
    assert r.status_code == 200 and r.json()["activa"] is False
    r = client.post(f"/politicas/{politica['id']}/desactivar", headers=headers_supervisor,
                    json={"motivo": "otra vez", "desactivada_por": "supervisor1"})
    assert r.status_code == 409


def test_no_habilitable_409(client, headers_supervisor):
    r = client.post("/politicas", headers=headers_supervisor, json={**FIRMA, "habilitada_por": "supervisor1"})
    assert r.status_code == 409
    assert "métricas" in r.json()["detail"]


def test_riesgo_alto_409(client, headers_supervisor):
    firma = {**FIRMA, "paso": "riesgo", "detonante": "lista_riesgos", "nivel_riesgo": "ALTO"}
    r = client.post("/politicas", headers=headers_supervisor, json={**firma, "habilitada_por": "supervisor1"})
    assert r.status_code == 409 and "ALTO" in r.json()["detail"]


def test_valida_firma_422(client, headers_supervisor):
    r = client.post("/politicas", headers=headers_supervisor,
                    json={**FIRMA, "paso": "otro", "nivel_riesgo": "ENORME", "habilitada_por": "s"})
    assert r.status_code == 422
    assert {e["loc"][-1] for e in r.json()["detail"]} == {"paso", "nivel_riesgo", "habilitada_por"}


def test_desactivar_inexistente_404(client, headers_supervisor):
    r = client.post("/politicas/999/desactivar", headers=headers_supervisor,
                    json={"motivo": "xxx", "desactivada_por": "supervisor1"})
    assert r.status_code == 404
