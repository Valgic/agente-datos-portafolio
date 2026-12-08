"""Cliente de Claude compartido por los agentes: llamadas con salida estructurada y errores claros."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal, TypeVar

import anthropic
from pydantic import BaseModel

from .config import get_settings

T = TypeVar("T", bound=BaseModel)
Effort = Literal["low", "medium", "high", "xhigh", "max"]

# Modelos que aceptan el fallback del lado del servidor ante un rechazo (stop_reason "refusal").
FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-fable-5-1", "claude-fable-5-2", "claude-sonnet-5-5"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class LLMError(RuntimeError):
    """Fallo al obtener una respuesta utilizable de Claude."""


@lru_cache(maxsize=1)
def get_client() -> anthropic.Anthropic:
    get_settings()  # carga .env (ANTHROPIC_API_KEY)
    return anthropic.Anthropic()


def ask_structured(*, system: str, prompt: str, output_model: type[T], effort: Effort = "medium",
                   max_tokens: int = 16000) -> T:
    """Envía un mensaje y devuelve la respuesta validada contra `output_model`."""
    model = get_settings().claude_model
    params = dict(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": prompt}],
        output_format=output_model,
        output_config={"effort": effort},
    )
    client = get_client()
    try:
        if model in FALLBACK_MODELS:
            response = client.beta.messages.parse(**params, betas=[FALLBACK_BETA], fallbacks="default")
        else:
            response = client.messages.parse(**params)
    except anthropic.AuthenticationError as e:
        raise LLMError("La API de Claude rechazó la credencial: revisa ANTHROPIC_API_KEY.") from e
    except anthropic.NotFoundError as e:
        raise LLMError(f"Modelo no encontrado: '{model}'. Revisa CLAUDE_MODEL en .env.") from e
    except anthropic.RateLimitError as e:
        raise LLMError("Límite de uso de la API de Claude alcanzado; intenta de nuevo en un momento.") from e
    except anthropic.BadRequestError as e:
        raise LLMError(f"Solicitud inválida a Claude: {e.message}") from e
    except anthropic.APIStatusError as e:
        raise LLMError(f"Error de la API de Claude ({e.status_code}): {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise LLMError("No se pudo conectar con la API de Claude.") from e

    if response.stop_reason == "refusal":
        raise LLMError("Claude declinó responder esta solicitud.")
    if response.stop_reason == "max_tokens":
        raise LLMError("La respuesta de Claude se cortó por el límite de tokens.")
    if response.parsed_output is None:
        raise LLMError("Claude no devolvió una respuesta con el formato esperado.")
    return response.parsed_output
