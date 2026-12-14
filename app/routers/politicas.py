from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.rate_limit import limitador_consultas
from app.core.security import Rol, requiere_rol
from app.db.models import PoliticaAutoResolucion
from app.db.session import obtener_fabrica_sesiones
from app.orquestador import politicas
from app.orquestador.configuracion import cargar_reglas
from app.schemas.politicas import (
    CandidataResponse,
    DesactivarPoliticaRequest,
    HabilitarPoliticaRequest,
    PoliticaResponse,
)

FabricaSesiones = Callable[[], Session]

router = APIRouter(
    prefix="/politicas",
    tags=["políticas de auto-resolución"],
    dependencies=[Depends(limitador_consultas), Depends(requiere_rol(Rol.supervisor))],
)


def _a_respuesta(p: PoliticaAutoResolucion) -> PoliticaResponse:
    return PoliticaResponse(
        id=p.id, firma=politicas.firma_de(p), decision=p.decision, activa=p.activa,
        habilitada_por=p.habilitada_por, habilitada_en=p.habilitada_en,
        desactivada_por=p.desactivada_por, desactivada_en=p.desactivada_en,
        motivo_desactivacion=p.motivo_desactivacion,
    )


@router.get("", response_model=list[PoliticaResponse])
def listar_politicas(fabrica: FabricaSesiones = Depends(obtener_fabrica_sesiones)):
    with fabrica() as session:
        return [_a_respuesta(p) for p in politicas.listar(session)]


@router.get("/candidatas", response_model=list[CandidataResponse])
def listar_candidatas(fabrica: FabricaSesiones = Depends(obtener_fabrica_sesiones)):
    with fabrica() as session:
        return politicas.listar_candidatas(session, cargar_reglas())


@router.post("", status_code=status.HTTP_201_CREATED, response_model=PoliticaResponse)
def habilitar_politica(
    solicitud: HabilitarPoliticaRequest,
    fabrica: FabricaSesiones = Depends(obtener_fabrica_sesiones),
):
    firma = solicitud.model_dump(mode="json", exclude={"habilitada_por"})
    with fabrica() as session:
        try:
            politica = politicas.habilitar(session, firma, solicitud.habilitada_por, cargar_reglas())
        except politicas.PoliticaNoPermitida as error:
            raise HTTPException(status.HTTP_409_CONFLICT, str(error))
        return _a_respuesta(politica)


@router.post("/{politica_id}/desactivar", response_model=PoliticaResponse)
def desactivar_politica(
    politica_id: int,
    solicitud: DesactivarPoliticaRequest,
    fabrica: FabricaSesiones = Depends(obtener_fabrica_sesiones),
):
    with fabrica() as session:
        politica = session.get(PoliticaAutoResolucion, politica_id)
        if politica is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Política no encontrada")
        if not politica.activa:
            raise HTTPException(status.HTTP_409_CONFLICT, "La política ya está inactiva")
        politicas.desactivar(session, politica, solicitud.motivo, solicitud.desactivada_por)
        return _a_respuesta(politica)
