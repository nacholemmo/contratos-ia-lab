"""Tests de la extracción estructurada: bloques, validación y reintento con el error.

Sin red: un cliente falso devuelve una respuesta armada a mano por cada llamada. El test que
llama a la API real está marcado `network` y `slow` (no corre por defecto).
"""

import base64
import io
import json
import logging
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from PIL import Image
from pydantic import ValidationError

from core.models import DNI
from extractor.documento import Documento, Pagina, cargar_documento
from extractor.evidencia import CodigoAdvertencia
from extractor.extraccion import (
    MAX_INTENTOS,
    SYSTEM_DNI,
    ExtraccionInvalida,
    bloques,
    describir_errores,
    extraer_dni,
)
from extractor.llm import LlmError

HAIKU = "claude-haiku-5-5"
NUMERO = "30123456"  # no debe aparecer nunca en un log


class FakeMessages:
    """Devuelve las respuestas en orden y guarda cada llamada."""

    def __init__(self, textos: list[str]):
        self.textos = list(textos)
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=self.textos.pop(0))],
            usage=SimpleNamespace(input_tokens=4_000, output_tokens=500),
            stop_reason="end_turn",
            _request_id="req_test",
        )


def cliente(*textos: str) -> SimpleNamespace:
    return SimpleNamespace(messages=FakeMessages(list(textos)))


def jpg() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(buffer, format="JPEG")
    return buffer.getvalue()


def documento(texto_pdf: str | None = None) -> Documento:
    return Documento(
        [
            Pagina("frente.jpg", 1, jpg(), None),
            Pagina("dorso.jpg", 1, jpg(), texto_pdf),
        ]
    )


def dni_json(**cambios) -> str:
    datos = {
        "numero": NUMERO,
        "apellido": "GÓMEZ",
        "nombre": "ANA LAURA",
        "fecha_nacimiento": "1990-05-17",
        "domicilio": "AV. CORRIENTES 1234, CABA",
        "numero_evidencia": {"texto": "30.123.456", "pagina": 1},
        "apellido_evidencia": {"texto": "GÓMEZ", "pagina": 1},
        "domicilio_evidencia": {"texto": "AV. CORRIENTES 1234, CABA", "pagina": 2},
    }
    return json.dumps({**datos, **cambios})


# --- bloques -------------------------------------------------------------------------------


def test_cada_pagina_va_numerada_con_su_imagen():
    contenido = bloques(documento())
    textos = [b["text"] for b in contenido if b["type"] == "text"]
    assert textos[:2] == ["Página 1", "Página 2"]
    imagenes = [b for b in contenido if b["type"] == "image"]
    assert len(imagenes) == 2
    assert imagenes[0]["source"]["media_type"] == "image/jpeg"
    assert base64.standard_b64decode(imagenes[0]["source"]["data"])[:3] == b"\xff\xd8\xff"


def test_la_capa_de_texto_va_delimitada_y_con_su_pagina():
    contenido = bloques(documento(texto_pdf="DOMICILIO: AV. CORRIENTES 1234"))
    [capa] = [b["text"] for b in contenido if b["type"] == "text" and "texto_pagina" in b["text"]]
    assert capa.startswith('<texto_pagina numero="2">')
    assert capa.endswith("</texto_pagina>")


def test_la_instruccion_va_al_final():
    """Las imágenes primero y el pedido después: así lo recomienda la guía de visión."""
    assert bloques(documento())[-1]["type"] == "text"


# --- extracción ----------------------------------------------------------------------------


def test_extrae_el_dni_en_un_intento():
    client = cliente(dni_json())
    resultado = extraer_dni(documento(), client, model=HAIKU)
    assert isinstance(resultado.datos, DNI)
    assert resultado.datos.numero == NUMERO
    assert resultado.datos.domicilio_evidencia.pagina == 2
    assert resultado.datos.sexo is None  # no vino: null, no inventado
    assert resultado.intentos == 1
    assert resultado.costo_usd == Decimal("0.00065")


def test_la_extraccion_sale_con_las_advertencias_de_evidencia():
    # Dorso con capa de texto que no trae el domicilio citado; el frente es una foto.
    client = cliente(dni_json())
    resultado = extraer_dni(documento(texto_pdf="Domicilio: otro"), client, model=HAIKU)
    assert [(a.campo, a.codigo) for a in resultado.advertencias] == [
        ("numero", CodigoAdvertencia.EVIDENCIA_NO_VERIFICABLE),
        ("apellido", CodigoAdvertencia.EVIDENCIA_NO_VERIFICABLE),
        ("domicilio", CodigoAdvertencia.EVIDENCIA_NO_ENCONTRADA),
    ]


def test_las_advertencias_no_hacen_reintentar():
    # Una evidencia que no se verifica es para que la revise una persona, no un error del modelo.
    client = cliente(dni_json(numero_evidencia={"texto": "otro", "pagina": 1}))
    resultado = extraer_dni(documento(), client, model=HAIKU)
    assert resultado.intentos == 1
    assert resultado.advertencias[0].codigo == CodigoAdvertencia.VALOR_NO_RESPALDADO


def test_pide_salida_estructurada_con_el_esquema_del_dni():
    client = cliente(dni_json())
    extraer_dni(documento(), client, model=HAIKU)
    [llamada] = client.messages.calls
    formato = llamada["output_config"]["format"]
    assert formato["type"] == "json_schema"
    assert "numero" in formato["schema"]["properties"]
    assert llamada["system"] == SYSTEM_DNI
    assert llamada["model"] == HAIKU


def test_el_prompt_trata_al_documento_como_dato():
    assert "ignoralos" in SYSTEM_DNI
    assert "null" in SYSTEM_DNI


def test_reintenta_con_el_error_y_corrige():
    client = cliente(dni_json(numero="30.123.456"), dni_json())
    resultado = extraer_dni(documento(), client, model=HAIKU)
    assert resultado.datos.numero == NUMERO
    assert resultado.intentos == 2
    assert resultado.costo_usd == Decimal("0.00130")

    segunda = client.messages.calls[1]["messages"]
    # user (documento) → assistant (su respuesta) → user (los errores)
    assert [m["role"] for m in segunda] == ["user", "assistant", "user"]
    assert segunda[1]["content"] == dni_json(numero="30.123.456")
    assert "numero" in segunda[2]["content"]
    # El documento no se reenvía en el mensaje de error: ya está en el historial.
    assert isinstance(segunda[2]["content"], str)


def test_json_cortado_tambien_se_reintenta():
    """Con stop_reason max_tokens el JSON llega incompleto: es un error de validación más."""
    client = cliente(dni_json()[:50], dni_json())
    assert extraer_dni(documento(), client, model=HAIKU).intentos == 2


def test_agota_los_intentos():
    client = cliente(*[dni_json(numero="30.123.456")] * MAX_INTENTOS)
    with pytest.raises(ExtraccionInvalida) as error:
        extraer_dni(documento(), client, model=HAIKU)
    assert len(client.messages.calls) == MAX_INTENTOS
    assert len(error.value.usos) == MAX_INTENTOS
    assert error.value.errores == ["numero: String should match pattern '^\\d{7,8}$'"]


def test_una_fecha_imposible_tambien_se_reintenta():
    """El schema dice `format: date`, pero el 30 de febrero lo rechaza recién pydantic."""
    client = cliente(dni_json(fecha_nacimiento="1990-02-30"), dni_json())
    assert extraer_dni(documento(), client, model=HAIKU).intentos == 2


def test_los_errores_no_traen_el_valor():
    client = cliente(*[dni_json(numero="30.123.456 X")] * MAX_INTENTOS)
    with pytest.raises(ExtraccionInvalida) as error:
        extraer_dni(documento(), client, model=HAIKU)
    assert "30.123.456" not in " ".join(error.value.errores)
    assert "30.123.456" not in str(error.value)


def test_describir_errores_de_una_respuesta_que_no_es_json():
    with pytest.raises(ValidationError) as error:
        DNI.model_validate_json("no es json")
    [descripcion] = describir_errores(error.value)
    assert descripcion.startswith("(respuesta): Invalid JSON")


def test_log_sin_contenido(caplog):
    caplog.set_level(logging.DEBUG)
    client = cliente(dni_json(numero="30.123.456"), dni_json())
    extraer_dni(documento(), client, model=HAIKU)
    assert "extraccion invalida modelo=DNI intento=1 errores=1" in caplog.text
    assert NUMERO not in caplog.text
    assert "GÓMEZ" not in caplog.text


def test_un_error_de_la_api_no_se_reintenta_aca():
    """Los 429 y 5xx ya los reintenta el SDK; acá solo se reintenta la validación."""

    class Rota:
        def create(self, **kwargs):
            request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
            raise anthropic.APIConnectionError(request=request)

    with pytest.raises(LlmError):
        extraer_dni(documento(), SimpleNamespace(messages=Rota()), model=HAIKU)


# --- llamada real --------------------------------------------------------------------------

LEGAJO = Path("data/synthetic/fotografiado/0042")


@pytest.mark.network
@pytest.mark.slow
def test_dni_real_del_set_fotografiado():
    """Un DNI del set (frente y dorso fotografiados) contra su ground truth. ~USD 0,001."""
    if not (LEGAJO / "esperado.json").exists():
        pytest.skip("falta el set: uv run --package synthetic generate --modo fotografiado")
    from extractor.settings import Settings, make_client

    esperado = json.loads((LEGAJO / "esperado.json").read_text())
    doc = next(d for d in esperado["documentos"] if d["tipo"] == "dni")
    archivos = [(f, (LEGAJO / "fotos" / f).read_bytes()) for f in doc["fotos"]]
    verdad = DNI.model_validate_json((LEGAJO / "datos" / doc["datos"]).read_text())

    settings = Settings()
    client = make_client(settings, settings.llm_timeout_extraccion_s)
    resultado = extraer_dni(cargar_documento(archivos), client, model=settings.llm_model)
    assert resultado.datos.numero == verdad.numero
    assert resultado.datos.apellido == verdad.apellido
    assert resultado.costo_usd < Decimal("0.01")
