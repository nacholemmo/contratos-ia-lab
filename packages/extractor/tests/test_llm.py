"""Tests del envoltorio del LLM: costo, registro de uso y logs sin contenido.

Sin red: un cliente falso devuelve respuestas armadas a mano. El único test que llama a la API
real está marcado `network` y `slow` (no corre por defecto).
"""

import datetime
import json
import logging
from decimal import Decimal
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from pydantic import BaseModel

from core.models import DNI, PolizaCaucion, ReciboSueldo, TituloPropiedad
from extractor.esquema import esquema_extraccion
from extractor.llm import (
    PRICES,
    LlmError,
    LlmRefusal,
    Price,
    call_llm,
    cost_usd,
    json_schema_de,
)

HAIKU = "claude-haiku-5-5"
# Texto que no debe aparecer nunca en un log.
SECRETO = "DNI 30.123.456 de Juana Pérez"


class FakeMessages:
    def __init__(self, response=None, error: Exception | None = None):
        self.response = response
        self.error = error
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.response


def fake_client(response=None, error: Exception | None = None) -> SimpleNamespace:
    return SimpleNamespace(messages=FakeMessages(response, error))


def fake_response(
    text: str = "contrato",
    input_tokens: int = 1_000,
    output_tokens: int = 200,
    stop_reason: str = "end_turn",
) -> SimpleNamespace:
    return SimpleNamespace(
        content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text=text),
        ],
        usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens),
        stop_reason=stop_reason,
        _request_id="req_test",
    )


# --- cost_usd ---------------------------------------------------------------------------


def test_costo_tarifa_normal():
    # 1.000 de entrada a USD 0,10/M + 200 de salida a USD 0,50/M = 0,0001 + 0,0001
    assert cost_usd(PRICES[HAIKU], 1_000, 200) == Decimal("0.0002")


def test_costo_es_decimal_exacto_sin_redondear():
    # Una llamada de clasificación cuesta fracciones de centavo: redondear a centavos daría 0.
    costo = cost_usd(PRICES[HAIKU], 1, 1)
    assert isinstance(costo, Decimal)
    assert costo == Decimal("0.0000006")


def test_costo_cero_tokens():
    assert cost_usd(PRICES[HAIKU], 0, 0) == Decimal(0)


def test_costo_justo_en_el_umbral_usa_tarifa_normal():
    # "100K tokens o menos" es tarifa normal: el umbral es inclusivo.
    assert cost_usd(PRICES[HAIKU], 100_000, 0) == Decimal("0.01")


def test_costo_arriba_del_umbral_usa_tarifa_larga_en_entrada_y_salida():
    # 100.001 × 0,50/M + 1.000 × 2,50/M
    assert cost_usd(PRICES[HAIKU], 100_001, 1_000) == Decimal("0.0500005") + Decimal("0.0025")


def test_costo_modelo_sin_tarifa_larga():
    precio = Price(input=Decimal("4"), output=Decimal("20"))
    assert cost_usd(precio, 1_000_000, 1_000_000) == Decimal("24")


# --- call_llm -----------------------------------------------------------------------------


def test_devuelve_texto_y_uso():
    client = fake_client(fake_response(text="dni", input_tokens=1_000, output_tokens=200))
    response = call_llm(client, system="clasificá", content=SECRETO, model=HAIKU)

    assert response.text == "dni"
    assert response.usage.model == HAIKU
    assert response.usage.input_tokens == 1_000
    assert response.usage.output_tokens == 200
    assert response.usage.cost_usd == Decimal("0.0002")
    assert response.usage.latency_s >= 0
    assert response.usage.request_id == "req_test"


def test_manda_effort_y_modelo():
    client = fake_client(fake_response())
    call_llm(client, system="clasificá", content="x", model=HAIKU, effort="low")

    kwargs = client.messages.calls[0]
    assert kwargs["model"] == HAIKU
    assert kwargs["output_config"] == {"effort": "low"}
    assert kwargs["messages"] == [{"role": "user", "content": "x"}]


def test_log_sin_contenido(caplog):
    client = fake_client(fake_response(text=SECRETO))
    with caplog.at_level(logging.DEBUG):
        call_llm(client, system=SECRETO, content=SECRETO, model=HAIKU)

    assert "llm call" in caplog.text
    assert "in=1000" in caplog.text
    assert SECRETO not in caplog.text


def test_modelo_sin_precio_no_llama():
    client = fake_client(fake_response())
    with pytest.raises(ValueError, match="sin precio"):
        call_llm(client, system="s", content="c", model="modelo-inventado")
    assert client.messages.calls == []


def test_refusal_levanta_error():
    client = fake_client(fake_response(stop_reason="refusal"))
    with pytest.raises(LlmRefusal):
        call_llm(client, system="s", content="c", model=HAIKU)


def test_max_tokens_avisa_y_devuelve(caplog):
    client = fake_client(fake_response(text="contr", stop_reason="max_tokens"))
    with caplog.at_level(logging.WARNING):
        response = call_llm(client, system="s", content="c", model=HAIKU)
    assert response.text == "contr"
    assert "max_tokens" in caplog.text


def test_error_de_api_se_traduce_y_se_loguea_sin_contenido(caplog):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    error = anthropic.APIConnectionError(message=SECRETO, request=request)
    client = fake_client(error=error)

    with caplog.at_level(logging.DEBUG), pytest.raises(LlmError) as excinfo:
        call_llm(client, system="s", content=SECRETO, model=HAIKU)

    assert "APIConnectionError" in caplog.text
    assert SECRETO not in caplog.text
    assert SECRETO not in str(excinfo.value)


def status_error(
    mensaje: str, status: int = 400, tipo: str = "invalid_request_error"
) -> anthropic.APIStatusError:
    """Un error HTTP como lo arma el SDK: el mensaje crudo vive en `body`."""
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx2.Response(status, request=request, headers={"request-id": "req_abc123"})
    body = {"type": "error", "error": {"type": tipo, "message": mensaje}}
    cls = anthropic.BadRequestError if status == 400 else anthropic.InternalServerError
    return cls(message=f"Error code: {status} - {body}", response=response, body=body)


def test_error_http_loguea_status_tipo_y_request_id(caplog):
    client = fake_client(error=status_error(SECRETO))

    with caplog.at_level(logging.DEBUG), pytest.raises(LlmError) as excinfo:
        call_llm(client, system="s", content="c", model=HAIKU)

    for esperado in ("BadRequestError", "status=400", "type=invalid_request_error", "req_abc123"):
        assert esperado in caplog.text
        assert esperado in str(excinfo.value)


def test_error_http_no_loguea_un_mensaje_que_cita_el_documento(caplog):
    mensaje = f"messages.0.content: texto inválido cerca de '{SECRETO}'"
    client = fake_client(error=status_error(mensaje))

    with caplog.at_level(logging.DEBUG), pytest.raises(LlmError) as excinfo:
        call_llm(client, system="s", content=SECRETO, model=HAIKU)

    assert SECRETO not in caplog.text
    assert SECRETO not in str(excinfo.value)


def test_error_de_schema_demasiado_complejo_queda_en_el_log(caplog):
    # El caso que motivó el cambio: con solo la clase del error, este 400 era indistinguible.
    client = fake_client(error=status_error("Schema is too complex for compilation"))

    with caplog.at_level(logging.DEBUG), pytest.raises(LlmError):
        call_llm(client, system="s", content="c", model=HAIKU)

    assert "Schema is too complex" in caplog.text


def test_error_sin_relacion_con_el_pedido_loguea_su_mensaje(caplog):
    client = fake_client(error=status_error("Overloaded", status=529, tipo="overloaded_error"))

    with caplog.at_level(logging.DEBUG), pytest.raises(LlmError):
        call_llm(client, system="s", content="c", model=HAIKU)

    assert "detalle='Overloaded'" in caplog.text


def test_error_http_sin_body_json_no_rompe(caplog):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx2.Response(502, request=request, text="<html>Bad Gateway</html>")
    error = anthropic.InternalServerError(message="502", response=response, body=None)
    client = fake_client(error=error)

    with caplog.at_level(logging.DEBUG), pytest.raises(LlmError):
        call_llm(client, system="s", content="c", model=HAIKU)

    assert "status=502" in caplog.text
    assert "request_id=None" in caplog.text


# --- llamada real -------------------------------------------------------------------------


@pytest.mark.network
@pytest.mark.slow
def test_llamada_real_a_haiku():
    from extractor.settings import Settings, make_client

    settings = Settings()
    response = call_llm(
        make_client(settings),
        system="Respondé solo con la palabra OK.",
        content="ping",
        model=HAIKU,
    )
    assert response.text.strip()
    assert response.usage.input_tokens > 0
    assert Decimal(0) < response.usage.cost_usd < Decimal("0.001")


# --- schema para salidas estructuradas -----------------------------------------------------


class ConFormatos(BaseModel):
    format: str  # un campo que se llama "format" no se toca
    vence: datetime.date | None = None


def test_el_schema_no_manda_format():
    schema = json_schema_de(esquema_extraccion(DNI))
    assert '"format"' not in json.dumps(schema)


def test_el_format_pasa_a_la_descripcion():
    schema = json_schema_de(ConFormatos)
    fecha = next(s for s in schema["properties"]["vence"]["anyOf"] if s["type"] == "string")
    assert "format" not in fecha
    assert "{format: date}" in fecha["description"]


class Interno(BaseModel):
    texto: str
    nota: str | None = None


class Anidado(BaseModel):
    nombre: str | None = None
    uno: Interno | None = None
    varios: list[Interno] = []


def _objetos(nodo):
    """Todos los nodos del schema que son objetos con `properties`, a cualquier profundidad."""
    if isinstance(nodo, list):
        for x in nodo:
            yield from _objetos(x)
    elif isinstance(nodo, dict):
        if "properties" in nodo:
            yield nodo
        for valor in nodo.values():
            yield from _objetos(valor)


@pytest.mark.parametrize("modelo", [esquema_extraccion(DNI), Anidado])
def test_todos_los_campos_son_required(modelo):
    schema = json_schema_de(modelo)
    objetos = list(_objetos(schema))
    assert objetos
    for objeto in objetos:
        assert sorted(objeto["required"]) == sorted(objeto["properties"])


@pytest.mark.parametrize("modelo", [DNI, ReciboSueldo, TituloPropiedad, PolizaCaucion])
def test_el_schema_entra_en_los_limites_explicitos(modelo):
    # Límites de la API: 24 parámetros opcionales y 16 con unión (anyOf o type en lista).
    # El DNI y el recibo están justo en 16: un campo opcional más necesita otra solución.
    schema = json_schema_de(esquema_extraccion(modelo))
    objetos = list(_objetos(schema))
    opcionales = sum(len(set(o["properties"]) - set(o.get("required", []))) for o in objetos)
    uniones = sum(
        1
        for o in objetos
        for p in o["properties"].values()
        if "anyOf" in p or isinstance(p.get("type"), list)
    )
    assert opcionales == 0
    assert uniones <= 16


def test_required_no_saca_el_null():
    # Requerido no es lo mismo que no-nullable: el modelo puede seguir respondiendo null.
    schema = json_schema_de(Anidado)
    tipos = [s.get("type") for s in schema["properties"]["nombre"]["anyOf"]]
    assert "null" in tipos


def test_la_respuesta_con_nulls_explicitos_valida():
    esquema = esquema_extraccion(DNI)
    campos = dict.fromkeys(esquema.model_fields)
    campos |= {"numero": "30123456", "apellido": "PEREZ"}
    assert esquema.model_validate_json(json.dumps(campos)).nombre is None


def test_un_campo_llamado_format_se_conserva():
    schema = json_schema_de(ConFormatos)
    assert schema["properties"]["format"]["type"] == "string"
    assert "format" in schema["required"]
