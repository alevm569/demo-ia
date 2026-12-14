"""MAIN ORQ: secuencia de pasos, reglas/políticas y manejo de errores.

Guarda el estado en Postgres después de cada paso, de modo que si algo
falla a mitad, el historial muestra exactamente hasta dónde llegó.
"""
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Onboarding, OnboardingEvento, ResolucionHumana
from app.orquestador import politicas, precedentes
from app.orquestador.agentes import Agente, construir_agentes
from app.orquestador.configuracion import cargar_permisos, cargar_reglas
from app.orquestador.estados import PASOS, Decision, Estado, Evento, TipoEscalamiento
from app.orquestador.permisos import PermisoDenegado, filtrar

logger = logging.getLogger("orquestador")


class OnboardingNoEncontrado(Exception):
    pass


class EstadoInvalido(Exception):
    pass


class Orquestador:
    def __init__(
        self,
        session: Session,
        reglas: dict[str, Any] | None = None,
        permisos: dict[str, Any] | None = None,
        agentes: dict[str, Agente] | None = None,
    ) -> None:
        self.session = session
        self.reglas = reglas or cargar_reglas()
        self.permisos = permisos or cargar_permisos()
        self.agentes = agentes or construir_agentes()

    # ------------------------------------------------------------------ API

    def crear(self, datos: dict[str, Any]) -> Onboarding:
        """Registra la solicitud (estado 'recibido') sin procesarla todavía."""
        onboarding = Onboarding(datos=datos, estado=Estado.recibido, resultados={})
        self.session.add(onboarding)
        self.session.flush()  # asigna el id
        self._evento(onboarding, Evento.recibido)
        self.session.commit()
        return onboarding

    def procesar(self, onboarding_id: uuid.UUID) -> Onboarding:
        """Corre la secuencia de un onboarding recién creado."""
        onboarding = self.obtener(onboarding_id)
        if onboarding.estado != Estado.recibido:
            raise EstadoInvalido(f"Solo se procesan casos en '{Estado.recibido}'")
        return self._ejecutar_desde(onboarding, 0)

    def iniciar(self, datos: dict[str, Any]) -> Onboarding:
        """Crear + procesar en una sola llamada (CLI y tests)."""
        return self._ejecutar_desde(self.crear(datos), 0)

    def obtener(self, onboarding_id: uuid.UUID) -> Onboarding:
        onboarding = self.session.get(Onboarding, onboarding_id)
        if onboarding is None:
            raise OnboardingNoEncontrado(str(onboarding_id))
        return onboarding

    def registrar_resolucion(
        self,
        onboarding_id: uuid.UUID,
        decision: Decision,
        justificacion: str,
        resuelto_por: str,
        respuesta_cliente: str | None = None,
    ) -> tuple[Onboarding, int | None]:
        """Guarda la decisión humana. Devuelve el índice del paso desde el que
        hay que continuar, o None si el caso quedó cerrado (rechazo)."""
        onboarding = self.session.get(Onboarding, onboarding_id, with_for_update=True)
        if onboarding is None:
            raise OnboardingNoEncontrado(str(onboarding_id))
        if onboarding.estado != Estado.en_revision_humana:
            raise EstadoInvalido(
                f"Solo se resuelven casos en '{Estado.en_revision_humana}', "
                f"este está en '{onboarding.estado}'"
            )

        escalamiento = onboarding.escalamiento
        self.session.add(
            ResolucionHumana(
                onboarding_id=onboarding.id,
                **escalamiento["firma"],
                decision=decision,
                justificacion=justificacion,
                respuesta_cliente=respuesta_cliente,
                resuelto_por=resuelto_por,
            )
        )
        self._evento(
            onboarding, Evento.resuelto, escalamiento["paso"],
            {"decision": decision, "justificacion": justificacion, "resuelto_por": resuelto_por},
        )
        onboarding.escalamiento = None

        if decision == Decision.rechazar:
            onboarding.estado = Estado.rechazado
            onboarding.paso_actual = None
            onboarding.respuesta_cliente = respuesta_cliente or self._mensaje(
                onboarding, "rechazado", self._ejemplos(escalamiento["precedentes"])
            )
            self._evento(onboarding, Evento.rechazado)
            self.session.commit()
            return onboarding, None

        # El caso vuelve a 'en_proceso' ya, para que no se resuelva dos veces, y
        # queda anotado el paso desde el que sigue (por si hay que reanudarlo).
        inicio = self._indice_siguiente(escalamiento)
        onboarding.estado = Estado.en_proceso
        onboarding.paso_actual = PASOS[inicio] if inicio < len(PASOS) else None
        self.session.commit()
        return onboarding, inicio

    def continuar(self, onboarding_id: uuid.UUID, inicio: int) -> Onboarding:
        return self._ejecutar_desde(self.obtener(onboarding_id), inicio)

    def resolver(
        self,
        onboarding_id: uuid.UUID,
        decision: Decision,
        justificacion: str,
        resuelto_por: str,
        respuesta_cliente: str | None = None,
    ) -> Onboarding:
        """Registrar la decisión humana y continuar en una sola llamada."""
        onboarding, inicio = self.registrar_resolucion(
            onboarding_id, decision, justificacion, resuelto_por, respuesta_cliente
        )
        return onboarding if inicio is None else self._ejecutar_desde(onboarding, inicio)

    # ---------------------------------------------------------- recuperación

    def reclamar_pendientes(self, antiguedad: timedelta) -> list[uuid.UUID]:
        """Marca como 'reanudado' cada caso que quedó a medias (sin cambios hace
        más de `antiguedad`) y devuelve sus ids. SKIP LOCKED + actualizar la
        fecha evita que dos instancias reanuden el mismo caso."""
        limite = datetime.now(UTC) - antiguedad
        casos = self.session.scalars(
            select(Onboarding)
            .where(
                Onboarding.estado.in_([Estado.recibido, Estado.en_proceso]),
                Onboarding.actualizado_en < limite,
            )
            .order_by(Onboarding.actualizado_en)
            .with_for_update(skip_locked=True)
        ).all()
        for caso in casos:
            caso.actualizado_en = func.now()
            self._evento(caso, Evento.reanudado, caso.paso_actual)
        self.session.commit()
        return [c.id for c in casos]

    def reanudar(self, onboarding_id: uuid.UUID) -> Onboarding:
        """Retoma un caso desde el paso en que quedó."""
        onboarding = self.obtener(onboarding_id)
        if onboarding.estado == Estado.recibido:
            return self._ejecutar_desde(onboarding, 0)
        if onboarding.estado != Estado.en_proceso:
            return onboarding  # ya lo terminó otro proceso

        paso = onboarding.paso_actual
        maximo = self.reglas["recuperacion"]["max_reanudaciones"]
        if self._contar_eventos(onboarding, Evento.reanudado) > maximo:
            # Algo en este caso tumba el proceso una y otra vez: a un humano.
            return self._escalar(
                onboarding, paso or PASOS[0], TipoEscalamiento.fallo,
                motivo=f"El caso se reanudó más de {maximo} veces sin terminar",
                detonante={"regla": "reanudaciones_agotadas"},
            )
        return self._ejecutar_desde(onboarding, PASOS.index(paso) if paso else len(PASOS))

    # ------------------------------------------------------------ secuencia

    def _ejecutar_desde(self, onboarding: Onboarding, inicio: int) -> Onboarding:
        for paso in PASOS[inicio:]:
            onboarding.estado = Estado.en_proceso
            onboarding.paso_actual = paso
            self._evento(onboarding, Evento.paso_iniciado, paso)
            self.session.commit()

            try:
                entrada = filtrar(self.permisos, paso, self._vista(onboarding))
                resultado = self.agentes[paso](entrada, self.reglas[paso])
            except PermisoDenegado as error:
                return self._escalar(
                    onboarding, paso, TipoEscalamiento.permiso,
                    motivo=str(error), detonante={"regla": "permiso_denegado"},
                )
            except Exception as error:  # cualquier fallo de un agente se escala
                logger.exception(
                    "Fallo en un agente",
                    extra={"onboarding_id": str(onboarding.id), "paso": paso},
                )
                detalle = {"error": type(error).__name__, "mensaje": str(error)}
                self._evento(onboarding, Evento.fallo, paso, detalle)
                return self._escalar(
                    onboarding, paso, TipoEscalamiento.fallo,
                    motivo=f"Error en el agente '{paso}': {detalle['error']}: {detalle['mensaje']}",
                    detonante={"regla": f"error:{detalle['error']}"},
                )

            datos_resultado = resultado.to_dict()
            # Se reasigna el dict para que SQLAlchemy detecte el cambio en el JSONB.
            onboarding.resultados = {**onboarding.resultados, paso: datos_resultado}
            self._evento(onboarding, Evento.paso_completado, paso, datos_resultado)
            self.session.commit()

            if resultado.escalar:
                return self._escalar(
                    onboarding, paso, TipoEscalamiento.regla,
                    motivo=resultado.motivo or f"El agente '{paso}' pidió escalar",
                    detonante=resultado.detonante or {"regla": "sin_detonante"},
                    soporte=resultado.soporte,
                    analisis=resultado.analisis,
                )

        onboarding.estado = Estado.completado
        onboarding.paso_actual = None
        onboarding.respuesta_cliente = (
            onboarding.resultados.get("respuesta", {}).get("salida", {}).get("mensaje")
        )
        self._evento(onboarding, Evento.completado)
        self.session.commit()
        return onboarding

    # ---------------------------------------------------------- escalamiento

    def _escalar(
        self,
        onboarding: Onboarding,
        paso: str,
        tipo: TipoEscalamiento,
        motivo: str,
        detonante: dict[str, Any],
        soporte: list[dict[str, Any]] | None = None,
        analisis: list[dict[str, Any]] | None = None,
    ) -> Onboarding:
        firma = {
            "paso": paso,
            "detonante": detonante["regla"],
            "nivel_riesgo": self._nivel_riesgo(onboarding),
            "tipo_cliente": onboarding.datos["tipo_cliente"],
            "tipo_cuenta": onboarding.datos["tipo_cuenta"],
        }
        metricas = precedentes.calcular_metricas(self.session, firma, self.reglas["precedentes"])
        escalamiento = {
            "tipo": tipo,
            "paso": paso,
            "motivo": motivo,
            "detonante": detonante,
            "soporte": soporte or [],
            "analisis": analisis or [],
            "firma": firma,
            "precedentes": metricas,
            "solucion_propuesta": self._solucion_propuesta(tipo, paso, metricas),
        }

        auto = self._intentar_auto_resolucion(onboarding, firma, metricas)
        escalamiento["auto_resolucion"] = auto
        onboarding.escalamiento = escalamiento
        self._evento(onboarding, Evento.escalado, paso, escalamiento)

        if auto["aplicada"]:
            self._evento(onboarding, Evento.auto_resuelto, paso, auto)
            onboarding.escalamiento = None
            self.session.commit()
            return self._ejecutar_desde(onboarding, self._indice_siguiente(escalamiento))

        onboarding.estado = Estado.en_revision_humana
        onboarding.respuesta_cliente = self._mensaje(
            onboarding, "en_revision", self._ejemplos(metricas)
        )
        self.session.commit()
        logger.warning(
            "Onboarding escalado a revisión humana",
            extra={"onboarding_id": str(onboarding.id), "paso": paso,
                   "tipo": tipo, "detonante": firma["detonante"]},
        )
        return onboarding

    def _intentar_auto_resolucion(
        self, onboarding: Onboarding, firma: dict[str, Any], metricas: dict[str, Any]
    ) -> dict[str, Any]:
        politica = politicas.buscar_activa(self.session, firma)
        if politica is None:
            return {"aplicada": False, "motivo": "Sin política habilitada para esta firma"}

        permitido, motivo = politicas.verificar(firma, metricas, self.reglas["auto_resolucion"])
        if not permitido:
            politicas.desactivar(self.session, politica, motivo, por="sistema")
            self._evento(onboarding, Evento.politica_desactivada, firma["paso"],
                         {"politica_id": politica.id, "motivo": motivo})
            logger.warning("Política de auto-resolución desactivada",
                           extra={"politica_id": politica.id, "motivo": motivo})
            return {"aplicada": False, "politica_id": politica.id,
                    "motivo": f"Política desactivada: {motivo}"}

        # Evita bucles: un paso se auto-resuelve como máximo una vez por caso.
        if self._ya_auto_resuelto(onboarding, firma["paso"]):
            return {"aplicada": False, "politica_id": politica.id,
                    "motivo": "Este paso ya se auto-resolvió una vez en este caso"}

        return {
            "aplicada": True,
            "politica_id": politica.id,
            "decision": politica.decision,
            "metricas": {"total": metricas["total"], "consistencia": metricas["consistencia"]},
        }

    def _contar_eventos(self, onboarding: Onboarding, evento: Evento) -> int:
        return self.session.scalar(
            select(func.count()).select_from(OnboardingEvento).where(
                OnboardingEvento.onboarding_id == onboarding.id, OnboardingEvento.evento == evento
            )
        )

    def _ya_auto_resuelto(self, onboarding: Onboarding, paso: str) -> bool:
        return self.session.scalar(
            select(OnboardingEvento.id).where(
                OnboardingEvento.onboarding_id == onboarding.id,
                OnboardingEvento.evento == Evento.auto_resuelto,
                OnboardingEvento.paso == paso,
            ).limit(1)
        ) is not None

    def _solucion_propuesta(self, tipo: TipoEscalamiento, paso: str, metricas: dict[str, Any]) -> str:
        por_defecto = self.reglas["escalamiento"]["solucion_por_defecto"]
        clave = paso if tipo == TipoEscalamiento.regla else tipo
        texto = por_defecto.get(clave, "Revisión manual del caso.")
        if metricas["total"] == 0:
            return f"{texto} Sin precedentes similares."
        texto += (
            f" Precedentes: {metricas['total']} caso(s) similar(es), decisión mayoritaria "
            f"'{metricas['decision_sugerida']}' ({metricas['consistencia']:.0%})."
        )
        if metricas["candidato_auto_resolucion"]:
            texto += " Cumple las métricas: un supervisor puede habilitar la auto-resolución."
        return texto

    # ------------------------------------------------------------- auxiliares

    @staticmethod
    def _indice_siguiente(escalamiento: dict[str, Any]) -> int:
        # Por regla: se acepta el resultado del paso -> sigue al próximo.
        # Por fallo/permiso: el paso no produjo resultado -> se reintenta.
        indice = PASOS.index(escalamiento["paso"])
        return indice + 1 if escalamiento["tipo"] == TipoEscalamiento.regla else indice

    @staticmethod
    def _ejemplos(metricas: dict[str, Any]) -> list[str]:
        return [e["respuesta_cliente"] for e in metricas.get("ejemplos", []) if e.get("respuesta_cliente")]

    def _vista(self, onboarding: Onboarding) -> dict[str, Any]:
        """Datos de la solicitud + salida de cada paso ya ejecutado."""
        salidas = {paso: r["salida"] for paso, r in onboarding.resultados.items()}
        return {**onboarding.datos, **salidas}

    def _nivel_riesgo(self, onboarding: Onboarding) -> str | None:
        return onboarding.resultados.get("riesgo", {}).get("salida", {}).get("nivel")

    def _mensaje(self, onboarding: Onboarding, tipo: str, ejemplos: list[str] | None = None) -> str | None:
        """Mensaje al cliente con el agente de respuesta (sin exponer el análisis)."""
        try:
            vista = {**self._vista(onboarding), "resultado": tipo, "ejemplos_respuesta": ejemplos or []}
            entrada = filtrar(self.permisos, "respuesta", vista)
            return self.agentes["respuesta"](entrada, self.reglas["respuesta"]).salida["mensaje"]
        except Exception:
            logger.exception("No se pudo generar el mensaje al cliente",
                             extra={"onboarding_id": str(onboarding.id), "tipo": tipo})
            return None

    def _evento(
        self, onboarding: Onboarding, evento: Evento,
        paso: str | None = None, detalle: dict[str, Any] | None = None,
    ) -> None:
        self.session.add(
            OnboardingEvento(onboarding_id=onboarding.id, paso=paso, evento=evento, detalle=detalle or {})
        )
        logger.info(
            "Evento de onboarding",
            extra={"onboarding_id": str(onboarding.id), "evento": evento, "paso": paso},
        )
