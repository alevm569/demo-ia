"""Llamada a Claude compartida por los agentes que usan LLM."""
import json
import os
from typing import Any

import anthropic

MODELO_POR_DEFECTO = "claude-opus-5-5"


class RespuestaInvalida(Exception):
    pass


def crear_cliente() -> anthropic.Anthropic:
    return anthropic.Anthropic(timeout=30.0, max_retries=2)


def modelo_configurado() -> str:
    return os.getenv("ANTHROPIC_MODEL", MODELO_POR_DEFECTO)


def llamar(
    cliente: anthropic.Anthropic,
    modelo: str,
    sistema: str,
    datos: dict[str, Any],
    esquema: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    """Envía `datos` como JSON dentro de <solicitud> y devuelve (texto, metadatos).
    Con `esquema`, Claude responde un JSON que cumple ese JSON Schema."""
    output_config: dict[str, Any] = {"effort": "low"}  # tareas cortas de redacción
    if esquema:
        output_config["format"] = {"type": "json_schema", "schema": esquema}

    respuesta = cliente.beta.messages.create(
        model=modelo,
        max_tokens=16000,
        # Si el modelo declina por política, el servidor reintenta con otro modelo.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config=output_config,
        system=sistema,
        messages=[{
            "role": "user",
            "content": f"<solicitud>\n{json.dumps(datos, ensure_ascii=False, indent=2)}\n</solicitud>",
        }],
    )

    if respuesta.stop_reason == "refusal":
        raise RespuestaInvalida("El modelo declinó la solicitud")
    if respuesta.stop_reason == "max_tokens":
        raise RespuestaInvalida("Respuesta truncada por max_tokens")

    texto = "".join(b.text for b in respuesta.content if b.type == "text").strip()
    if not texto:
        raise RespuestaInvalida("Respuesta vacía")

    uso = getattr(respuesta, "usage", None)
    return texto, {
        "modelo": respuesta.model,
        "request_id": getattr(respuesta, "_request_id", None),
        "tokens_entrada": getattr(uso, "input_tokens", None),
        "tokens_salida": getattr(uso, "output_tokens", None),
    }
