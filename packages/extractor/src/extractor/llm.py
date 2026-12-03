"""Única puerta de salida al LLM: llama, mide (tokens, costo, latencia) y loguea sin contenido.

El resto del extractor no importa `anthropic`: si mañana cambia el proveedor, cambia este archivo.
"""

import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

import anthropic
from pydantic import BaseModel

logger = logging.getLogger(__name__)

Effort = Literal["low", "medium", "high", "xhigh", "max"]


@dataclass(frozen=True)
class Price:
    """Precio de un modelo en USD por millón de tokens.

    Algunos modelos cobran más cuando el prompt es largo: por encima de `long_threshold`
    tokens de entrada, toda la llamada se cobra con la tarifa larga.
    """

    input: Decimal
    output: Decimal
    long_threshold: int | None = None
    long_input: Decimal | None = None
    long_output: Decimal | None = None


# Fuente: página de precios de Anthropic (octubre de 2026). Verificar antes de confiar en un total.
PRICES: dict[str, Price] = {
    "claude-haiku-5-5": Price(
        input=Decimal("0.10"),
        output=Decimal("0.50"),
        long_threshold=100_000,
        long_input=Decimal("0.50"),
        long_output=Decimal("2.50"),
    ),
}


def cost_usd(price: Price, input_tokens: int, output_tokens: int) -> Decimal:
    """Costo exacto de una llamada en USD, sin redondear."""
    in_rate, out_rate = price.input, price.output
    if price.long_threshold is not None and input_tokens > price.long_threshold:
        in_rate = price.long_input
        out_rate = price.long_output
    return (Decimal(input_tokens) * in_rate + Decimal(output_tokens) * out_rate) / 1_000_000


class LlmUsage(BaseModel):
    """Lo único que se registra de una llamada: metadatos, nunca el texto."""

    model: str
    input_tokens: int
    output_tokens: int  # incluye los tokens de pensamiento
    cost_usd: Decimal
    latency_s: float
    stop_reason: str | None
    request_id: str | None


class LlmResponse(BaseModel):
    text: str
    usage: LlmUsage


class LlmError(Exception):
    """Falló la llamada al LLM (red, límite de uso, error de la API). Sin contenido."""


class LlmRefusal(LlmError):
    """El modelo se negó a responder (stop_reason == "refusal")."""


def call_llm(
    client: anthropic.Anthropic,
    *,
    system: str,
    content: str | list[dict[str, Any]],
    model: str,
    max_tokens: int = 1024,
    effort: Effort = "low",
    history: Sequence[dict[str, Any]] = (),
    output_schema: dict[str, Any] | None = None,
) -> LlmResponse:
    """Una llamada al modelo. `content` es texto o bloques (por ejemplo, un PDF en base64).

    - `history`: turnos anteriores (user/assistant) que van antes de `content`; lo usa el
      reintento de la extracción para mostrarle al modelo su respuesta y el error.
    - `output_schema`: JSON Schema de la respuesta (salidas estructuradas). La API garantiza
      la forma del JSON, no que los datos sean correctos: validar sigue siendo cosa nuestra.
    """
    # Sin precio no se puede medir el costo: se corta antes de gastar.
    if model not in PRICES:
        raise ValueError(f"modelo sin precio en PRICES: {model}")

    output_config: dict[str, Any] = {"effort": effort}
    if output_schema is not None:
        output_config["format"] = {"type": "json_schema", "schema": output_schema}

    start = time.perf_counter()
    try:
        response = client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=[*history, {"role": "user", "content": content}],
            output_config=output_config,
        )
    except anthropic.APIError as e:
        latency = time.perf_counter() - start
        # Solo el tipo de error: el mensaje de la API podría citar parte del documento.
        logger.error("llm error model=%s error=%s latency=%.2fs", model, type(e).__name__, latency)
        raise LlmError(type(e).__name__) from e
    latency = time.perf_counter() - start

    usage = LlmUsage(
        model=model,
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
        cost_usd=cost_usd(PRICES[model], response.usage.input_tokens, response.usage.output_tokens),
        latency_s=latency,
        stop_reason=response.stop_reason,
        request_id=getattr(response, "_request_id", None),
    )
    logger.info(
        "llm call model=%s in=%d out=%d cost_usd=%s latency=%.2fs stop=%s request_id=%s",
        usage.model,
        usage.input_tokens,
        usage.output_tokens,
        usage.cost_usd,
        usage.latency_s,
        usage.stop_reason,
        usage.request_id,
    )

    if response.stop_reason == "refusal":
        raise LlmRefusal(f"refusal request_id={usage.request_id}")
    if response.stop_reason == "max_tokens":
        logger.warning("llm respuesta cortada por max_tokens request_id=%s", usage.request_id)

    text = "".join(block.text for block in response.content if block.type == "text")
    return LlmResponse(text=text, usage=usage)


def json_schema_de(modelo: type[BaseModel]) -> dict[str, Any]:
    """El JSON Schema de `modelo` como lo acepta la API de salidas estructuradas.

    La API no admite algunas restricciones (`minLength`, `minimum`, `pattern` en ciertos
    casos): `transform_schema` las saca y las pasa a la descripción. Por eso lo que vuelve
    hay que validarlo igual con pydantic.

    Además saca `format` (ej. `date`): la API lo compila como una gramática propia y, sumado
    a los `anyOf` de los campos opcionales, el schema del DNI pasaba el tope de compilación
    ("Schema is too complex"). Queda en la descripción y lo valida pydantic.

    Y marca todos los campos como `required`: cada campo opcional duplica una parte de la
    gramática, y 16 opcionales que además son `X | null` hacían que la compilación tardara
    147 s y terminara en 400. Un campo requerido y nullable dice lo mismo ("puede ser
    null"), pero obliga al modelo a escribir el null en vez de omitir la clave.
    """
    return _todo_obligatorio(_sin_format(anthropic.transform_schema(modelo)))


def _todo_obligatorio(nodo: Any) -> Any:
    """Copia del schema donde cada objeto con `properties` las lista todas en `required`.

    Tiene que llegar a todos los objetos: el raíz, los de `$defs` y los anidados en
    `anyOf` o `items`.
    """
    if isinstance(nodo, list):
        return [_todo_obligatorio(x) for x in nodo]
    if not isinstance(nodo, dict):
        return nodo
    copia: dict[str, Any] = {}
    for clave, valor in nodo.items():
        if clave in ("properties", "$defs"):
            # Mapean nombres a schemas: un campo llamado "properties" no es un objeto.
            copia[clave] = {nombre: _todo_obligatorio(s) for nombre, s in valor.items()}
        else:
            copia[clave] = _todo_obligatorio(valor)
    if isinstance(nodo.get("properties"), dict):
        # list(dict) da las claves en orden de inserción: la salida respeta el del schema.
        copia["required"] = list(nodo["properties"])
    return copia


def _sin_format(nodo: Any) -> Any:
    """Copia del schema sin `format`, que pasa a la descripción como `{format: date}`."""
    if isinstance(nodo, list):
        return [_sin_format(x) for x in nodo]
    if not isinstance(nodo, dict):
        return nodo
    copia: dict[str, Any] = {}
    for clave, valor in nodo.items():
        if clave in ("properties", "$defs"):
            # Mapean nombres (de campo o de definición) a schemas: un campo que se llame
            # "format" se conserva; solo se limpia su schema.
            copia[clave] = {nombre: _sin_format(s) for nombre, s in valor.items()}
        elif clave != "format":
            copia[clave] = _sin_format(valor)
    if isinstance(nodo.get("format"), str):
        nota = f"{{format: {nodo['format']}}}"
        previa = copia.get("description")
        copia["description"] = f"{previa}\n\n{nota}" if previa else nota
    return copia
