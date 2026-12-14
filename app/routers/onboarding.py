import logging
import uuid
from collections.abc import Callable

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.rate_limit import limitador_consultas, limitador_onboarding
from app.core.security import Rol, requiere_rol
from app.db.models import Onboarding
from app.db.session import obtener_fabrica_sesiones
from app.orquestador.estados import Estado
from app.orquestador.orquestador import EstadoInvalido, OnboardingNoEncontrado, Orquestador
from app.schemas.onboarding import (
    CasoPendiente,
    OnboardingAceptado,
    OnboardingDetalle,
    OnboardingRequest,
    OnboardingResumen,
    ResolucionRequest,
)

logger = logging.getLogger("api.onboarding")

FabricaSesiones = Callable[[], Session]

router = APIRouter(prefix="/onboarding", tags=["onboarding"])

# El límite va antes que la API key: también frena intentos de adivinarla.
CREAR = [Depends(limitador_onboarding), Depends(requiere_rol(Rol.cliente))]
CONSULTAR = [Depends(limitador_consultas)]
ANALIZAR = [Depends(limitador_consultas), Depends(requiere_rol(Rol.analista))]


# --- Tareas en segundo plano ----------------------------------------------
# Corren después de enviar la respuesta, con su propia sesión de BD. Si el
# servidor se reinicia a mitad, el ciclo de recuperación las retoma.

def _procesar(fabrica: FabricaSesiones, onboarding_id: uuid.UUID) -> None:
    try:
        with fabrica() as session:
            Orquestador(session).procesar(onboarding_id)
    except Exception:
        logger.exception("Fallo al procesar onboarding", extra={"onboarding_id": str(onboarding_id)})


def _continuar(fabrica: FabricaSesiones, onboarding_id: uuid.UUID, inicio: int) -> None:
    try:
        with fabrica() as session:
            Orquestador(session).continuar(onboarding_id, inicio)
    except Exception:
        logger.exception("Fallo al continuar onboarding", extra={"onboarding_id": str(onboarding_id)})


# --- Cliente --------------------------------------------------------------

@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=OnboardingAceptado,
             dependencies=CREAR)
def crear_onboarding(
    solicitud: OnboardingRequest,
    tareas: BackgroundTasks,
    fabrica: FabricaSesiones = Depends(obtener_fabrica_sesiones),
) -> OnboardingAceptado:
    with fabrica() as session:
        onboarding = Orquestador(session).crear(solicitud.model_dump(mode="json"))
    tareas.add_task(_procesar, fabrica, onboarding.id)
    return OnboardingAceptado(
        onboarding_id=onboarding.id,
        estado=onboarding.estado,
        detalle="Solicitud recibida; consulta GET /onboarding/{id} para ver el avance",
    )


@router.get(
    "/{onboarding_id}",
    response_model=OnboardingDetalle | OnboardingResumen,
    dependencies=CONSULTAR,
    summary="Estado del onboarding (el detalle completo solo con clave de analista)",
)
def obtener_onboarding(
    onboarding_id: uuid.UUID,
    rol: Rol = Depends(requiere_rol(Rol.cliente)),
    fabrica: FabricaSesiones = Depends(obtener_fabrica_sesiones),
) -> OnboardingDetalle | OnboardingResumen:
    with fabrica() as session:
        try:
            ob = Orquestador(session).obtener(onboarding_id)
        except OnboardingNoEncontrado:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Onboarding no encontrado")

        if rol < Rol.analista:
            return OnboardingResumen(
                onboarding_id=ob.id, estado=ob.estado, respuesta_cliente=ob.respuesta_cliente,
                creado_en=ob.creado_en, actualizado_en=ob.actualizado_en,
            )
        return OnboardingDetalle(
            onboarding_id=ob.id,
            estado=ob.estado,
            paso_actual=ob.paso_actual,
            respuesta_cliente=ob.respuesta_cliente,
            datos=ob.datos,
            resultados=ob.resultados,
            escalamiento=ob.escalamiento,
            historial=[
                {"evento": e.evento, "paso": e.paso, "creado_en": e.creado_en} for e in ob.eventos
            ],
            creado_en=ob.creado_en,
            actualizado_en=ob.actualizado_en,
        )


# --- Analista -------------------------------------------------------------

@router.get("", response_model=list[CasoPendiente], dependencies=ANALIZAR,
            summary="Casos en revisión humana (más antiguos primero)")
def listar_pendientes(
    limite: int = Query(50, ge=1, le=200),
    fabrica: FabricaSesiones = Depends(obtener_fabrica_sesiones),
) -> list[CasoPendiente]:
    with fabrica() as session:
        casos = session.scalars(
            select(Onboarding)
            .where(Onboarding.estado == Estado.en_revision_humana)
            .order_by(Onboarding.actualizado_en)
            .limit(limite)
        ).all()
        return [
            CasoPendiente(
                onboarding_id=c.id,
                paso=(c.escalamiento or {}).get("paso"),
                motivo=(c.escalamiento or {}).get("motivo"),
                solucion_propuesta=(c.escalamiento or {}).get("solucion_propuesta"),
                actualizado_en=c.actualizado_en,
            )
            for c in casos
        ]


@router.post(
    "/{onboarding_id}/resolve",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=OnboardingAceptado,
    dependencies=ANALIZAR,
)
def resolver_onboarding(
    onboarding_id: uuid.UUID,
    resolucion: ResolucionRequest,
    tareas: BackgroundTasks,
    fabrica: FabricaSesiones = Depends(obtener_fabrica_sesiones),
) -> OnboardingAceptado:
    with fabrica() as session:
        try:
            onboarding, inicio = Orquestador(session).registrar_resolucion(
                onboarding_id,
                resolucion.decision,
                resolucion.justificacion,
                resolucion.resuelto_por,
                resolucion.respuesta_cliente,
            )
        except OnboardingNoEncontrado:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Onboarding no encontrado")
        except EstadoInvalido as error:
            raise HTTPException(status.HTTP_409_CONFLICT, str(error))

    if inicio is not None:
        tareas.add_task(_continuar, fabrica, onboarding.id, inicio)
        detalle = "Decisión registrada; el proceso continúa"
    else:
        detalle = "Decisión registrada; caso cerrado"
    return OnboardingAceptado(onboarding_id=onboarding.id, estado=onboarding.estado, detalle=detalle)
