"""CLI para operar el orquestador sin pasar por el API.

  python -m app.orquestador.cli iniciar '{"nombre": "...", ...}'
  python -m app.orquestador.cli ver <onboarding_id> [--historial]
  python -m app.orquestador.cli resolver <onboarding_id> aprobar|rechazar \
      --justificacion "..." --por analista1 [--respuesta "..."]

  # Auto-resolución (supervisor)
  python -m app.orquestador.cli politicas candidatas
  python -m app.orquestador.cli politicas listar
  python -m app.orquestador.cli politicas habilitar --paso identidad \
      --detonante digito_verificador --tipo-cliente personal --tipo-cuenta ahorros \
      [--nivel-riesgo MEDIO] --por supervisor1
  python -m app.orquestador.cli politicas desactivar <politica_id> --motivo "..." --por supervisor1

Los logs salen por stderr en JSON; el resultado sale por stdout.
"""
import argparse
import json
import sys
import uuid

from pydantic import ValidationError

from app.core.logging_json import configurar_logging
from app.db.models import Onboarding, PoliticaAutoResolucion
from app.db.session import nueva_sesion
from app.orquestador import politicas
from app.orquestador.configuracion import cargar_reglas
from app.orquestador.estados import Decision
from app.orquestador.orquestador import EstadoInvalido, OnboardingNoEncontrado, Orquestador
from app.schemas.onboarding import OnboardingRequest


def _onboarding(onboarding: Onboarding, historial: bool) -> dict:
    datos = {
        "id": str(onboarding.id),
        "estado": onboarding.estado,
        "paso_actual": onboarding.paso_actual,
        "respuesta_cliente": onboarding.respuesta_cliente,
        "datos": onboarding.datos,
        "resultados": onboarding.resultados,
        "escalamiento": onboarding.escalamiento,
    }
    if historial:
        datos["historial"] = [
            {"evento": e.evento, "paso": e.paso, "creado_en": e.creado_en.isoformat()}
            for e in onboarding.eventos
        ]
    return datos


def _politica(p: PoliticaAutoResolucion) -> dict:
    return {
        "id": p.id, "firma": politicas.firma_de(p), "decision": p.decision, "activa": p.activa,
        "habilitada_por": p.habilitada_por, "habilitada_en": p.habilitada_en,
        "desactivada_por": p.desactivada_por, "motivo_desactivacion": p.motivo_desactivacion,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="orquestador")
    sub = parser.add_subparsers(dest="comando", required=True)

    p = sub.add_parser("iniciar", help="Crea y procesa un onboarding")
    p.add_argument("json", help="Solicitud en JSON (mismo formato que POST /onboarding)")

    p = sub.add_parser("ver", help="Muestra un onboarding")
    p.add_argument("id", type=uuid.UUID)
    p.add_argument("--historial", action="store_true")

    p = sub.add_parser("resolver", help="Análisis humano de un caso escalado")
    p.add_argument("id", type=uuid.UUID)
    p.add_argument("decision", choices=[d.value for d in Decision])
    p.add_argument("--justificacion", required=True)
    p.add_argument("--por", required=True, help="Quién resuelve")
    p.add_argument("--respuesta", help="Mensaje al cliente (opcional)")

    p_pol = sub.add_parser("politicas", help="Auto-resolución (supervisor)")
    sub_pol = p_pol.add_subparsers(dest="accion", required=True)
    sub_pol.add_parser("candidatas", help="Firmas con precedentes y si se pueden habilitar")
    sub_pol.add_parser("listar", help="Políticas creadas (activas e inactivas)")
    p = sub_pol.add_parser("habilitar", help="Habilita la auto-resolución de una firma")
    p.add_argument("--paso", required=True)
    p.add_argument("--detonante", required=True)
    p.add_argument("--nivel-riesgo", default=None)
    p.add_argument("--tipo-cliente", required=True)
    p.add_argument("--tipo-cuenta", required=True)
    p.add_argument("--por", required=True)
    p = sub_pol.add_parser("desactivar", help="Desactiva una política")
    p.add_argument("id", type=int)
    p.add_argument("--motivo", required=True)
    p.add_argument("--por", required=True)
    return parser


def _ejecutar(args, session) -> object:
    orq = Orquestador(session)
    if args.comando == "iniciar":
        datos = OnboardingRequest.model_validate_json(args.json).model_dump(mode="json")
        return _onboarding(orq.iniciar(datos), False)
    if args.comando == "ver":
        return _onboarding(orq.obtener(args.id), args.historial)
    if args.comando == "resolver":
        ob = orq.resolver(args.id, Decision(args.decision), args.justificacion, args.por, args.respuesta)
        return _onboarding(ob, False)

    reglas = cargar_reglas()
    if args.accion == "candidatas":
        return politicas.listar_candidatas(session, reglas)
    if args.accion == "listar":
        return [_politica(p) for p in politicas.listar(session)]
    if args.accion == "habilitar":
        firma = {"paso": args.paso, "detonante": args.detonante, "nivel_riesgo": args.nivel_riesgo,
                 "tipo_cliente": args.tipo_cliente, "tipo_cuenta": args.tipo_cuenta}
        return _politica(politicas.habilitar(session, firma, args.por, reglas))
    politica = session.get(PoliticaAutoResolucion, args.id)
    if politica is None:
        raise LookupError(f"Política {args.id} no existe")
    return _politica(politicas.desactivar(session, politica, args.motivo, args.por))


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    configurar_logging(stream=sys.stderr)
    with nueva_sesion() as session:
        try:
            resultado = _ejecutar(args, session)
        except ValidationError as error:
            print(error, file=sys.stderr)
            return 2
        except (OnboardingNoEncontrado, EstadoInvalido, politicas.PoliticaNoPermitida, LookupError) as error:
            print(f"Error: {error}", file=sys.stderr)
            return 1
    print(json.dumps(resultado, indent=2, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
