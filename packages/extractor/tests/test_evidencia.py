"""Tests de la verificación determinística de la evidencia (Fase 4, paso 4).

Sin LLM: se arma a mano lo que "devolvió" el modelo (un DNI con su evidencia) y el documento
del que salió, con o sin capa de texto.
"""

import io
from datetime import date
from decimal import Decimal

import pytest
from PIL import Image

from core.models import DNI, Evidencia, Moneda, Sexo
from extractor.documento import Documento, Pagina
from extractor.evidencia import (
    Advertencia,
    CodigoAdvertencia,
    contiene,
    evidencias,
    formas_impresas,
    normalizar,
    valor_respaldado,
    verificar_evidencia,
)

NUMERO = "30123456"  # no debe aparecer nunca en una advertencia


def jpg() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(buffer, format="JPEG")
    return buffer.getvalue()


def foto(n: int = 2) -> Documento:
    """Frente y dorso como fotos: sin capa de texto."""
    return Documento([Pagina(f"IMG_{i}.jpg", 1, jpg(), None) for i in range(n)])


def pdf(*textos: str) -> Documento:
    """Un PDF digital: cada página con su capa de texto."""
    return Documento(
        [Pagina("dni.pdf", i, jpg(), texto) for i, texto in enumerate(textos, start=1)]
    )


def dni(**cambios) -> DNI:
    datos = {
        "numero": NUMERO,
        "apellido": "GÓMEZ",
        "numero_evidencia": Evidencia(texto="30.123.456", pagina=1),
        "apellido_evidencia": Evidencia(texto="GÓMEZ", pagina=1),
    }
    return DNI(**{**datos, **cambios})


FRENTE = "FICHA DE IDENTIDAD\nApellido GÓMEZ\nDocumento 30.123.456"


# --- normalizar y contiene -----------------------------------------------------------------


def test_normalizar_ignora_mayusculas_y_espacios_repetidos():
    assert normalizar("  Gómez\n  Ana\tLaura ") == "gómez ana laura"


def test_normalizar_conserva_los_acentos():
    assert normalizar("PÉREZ") != normalizar("PEREZ")


def test_normalizar_unifica_espacios_raros_de_pdf():
    assert normalizar("AV. CORRIENTES") == normalizar("AV. CORRIENTES")


def test_contiene_un_fragmento_cortado_en_dos_lineas():
    assert contiene("Domicilio AV. CORRIENTES\n1234, CABA", "av. corrientes 1234")


# --- evidencias ----------------------------------------------------------------------------


def test_evidencias_recorre_solo_los_datos_con_cita():
    campos = [campo for campo, _, _ in evidencias(dni(nombre="ANA"))]
    # `nombre` tiene valor pero no evidencia: eso lo reporta el paso 6, no este.
    assert campos == ["numero", "apellido"]


def test_evidencias_saltea_un_dato_null_aunque_tenga_cita():
    datos = dni(fecha_nacimiento=None, fecha_nacimiento_evidencia=Evidencia(texto="x", pagina=1))
    assert "fecha_nacimiento" not in [campo for campo, _, _ in evidencias(datos)]


# --- formas_impresas y valor_respaldado (TODO(human)) --------------------------------------


def test_un_texto_se_respalda_a_si_mismo():
    assert valor_respaldado("GÓMEZ", "Apellido GÓMEZ")


def test_numero_de_dni_con_puntos():
    assert valor_respaldado(NUMERO, "30.123.456")


def test_numero_de_dni_sin_puntos():
    assert valor_respaldado(NUMERO, "Documento 30123456")


def test_numero_de_siete_digitos_con_puntos():
    assert valor_respaldado("8123456", "8.123.456")


def test_cuil_con_guiones():
    assert valor_respaldado("20301234567", "CUIL 20-30123456-7")


def test_otro_numero_no_respalda():
    assert not valor_respaldado(NUMERO, "30.123.457")


@pytest.mark.parametrize("impresa", ["17/05/1990", "17 MAY 1990", "1990-05-17"])
def test_fecha_en_sus_formas_impresas(impresa):
    assert valor_respaldado(date(1990, 5, 17), impresa)


def test_otra_fecha_no_respalda():
    assert not valor_respaldado(date(1990, 5, 17), "18/05/1990")


def test_enum_por_su_valor():
    assert valor_respaldado(Sexo.F, "Sexo F")


def test_monto_con_separadores_argentinos():
    assert valor_respaldado(Decimal("1234567.89"), "Neto $ 1.234.567,89")


def test_monto_entero_sin_centavos():
    assert valor_respaldado(Decimal("500000.00"), "Neto $ 500.000")


def test_monto_con_centavos_no_se_respalda_sin_ellos():
    assert not valor_respaldado(Decimal("500000.50"), "Neto $ 500.000")


@pytest.mark.parametrize("impreso", ["SEPTIEMBRE 2025", "Setiembre de 2025", "09/2025"])
def test_periodo_liquidado(impreso):
    assert valor_respaldado("2025-09", impreso)


def test_otro_periodo_no_respalda():
    assert not valor_respaldado("2025-09", "AGOSTO 2025")


@pytest.mark.parametrize(
    ("fecha", "impresa"),
    [
        (date(2025, 5, 17), "17 de mayo de 2025"),
        (date(2024, 3, 1), "1° de marzo de 2024"),
        (date(1990, 5, 17), "17.05.1990"),
    ],
)
def test_fecha_en_letras_y_con_puntos(fecha, impresa):
    assert valor_respaldado(fecha, impresa)


def test_moneda_por_el_simbolo_del_monto():
    assert valor_respaldado(Moneda.ARS, "$ 250.000")
    assert valor_respaldado(Moneda.USD, "USD 18.000")


def test_dolares_no_se_respaldan_con_pesos():
    assert not valor_respaldado(Moneda.USD, "$ 250.000")


def test_formas_impresas_devuelve_textos():
    formas = formas_impresas(date(1990, 5, 17))
    assert formas and all(isinstance(f, str) for f in formas)


# --- verificar_evidencia -------------------------------------------------------------------


def test_pdf_con_la_cita_en_su_pagina_no_tiene_advertencias():
    assert verificar_evidencia(dni(), pdf(FRENTE, "Domicilio ...")) == []


def test_pdf_con_una_cita_que_no_esta_en_la_pagina():
    datos = dni(apellido="GÓMEZ", apellido_evidencia=Evidencia(texto="GÓMEZ", pagina=2))
    assert verificar_evidencia(datos, pdf(FRENTE, "Domicilio ...")) == [
        Advertencia("apellido", CodigoAdvertencia.EVIDENCIA_NO_ENCONTRADA)
    ]


def test_pagina_inexistente():
    datos = dni(apellido_evidencia=Evidencia(texto="GÓMEZ", pagina=3))
    assert verificar_evidencia(datos, foto(2)) == [
        Advertencia("numero", CodigoAdvertencia.EVIDENCIA_NO_VERIFICABLE),
        Advertencia("apellido", CodigoAdvertencia.PAGINA_INEXISTENTE),
    ]


def test_foto_coherente_queda_como_no_verificable():
    assert verificar_evidencia(dni(), foto()) == [
        Advertencia("numero", CodigoAdvertencia.EVIDENCIA_NO_VERIFICABLE),
        Advertencia("apellido", CodigoAdvertencia.EVIDENCIA_NO_VERIFICABLE),
    ]


def test_valor_que_no_esta_en_su_propia_cita():
    datos = dni(numero_evidencia=Evidencia(texto="31.999.000", pagina=1))
    advertencias = verificar_evidencia(datos, foto())
    assert advertencias[0] == Advertencia("numero", CodigoAdvertencia.VALOR_NO_RESPALDADO)


def test_valor_no_respaldado_tambien_en_pdf():
    # El valor se compara con la cita antes que la cita con la página: es el más grave.
    datos = dni(numero_evidencia=Evidencia(texto="Documento", pagina=1))
    assert verificar_evidencia(datos, pdf(FRENTE))[0] == Advertencia(
        "numero", CodigoAdvertencia.VALOR_NO_RESPALDADO
    )


def test_pdf_escaneado_sin_capa_de_texto_es_como_una_foto():
    documento = Documento([Pagina("escaneo.pdf", 1, jpg(), None)])
    datos = dni(apellido_evidencia=None)
    assert verificar_evidencia(datos, documento) == [
        Advertencia("numero", CodigoAdvertencia.EVIDENCIA_NO_VERIFICABLE)
    ]


def test_las_advertencias_no_traen_el_valor_ni_la_cita():
    datos = dni(numero_evidencia=Evidencia(texto="31.999.000", pagina=1))
    texto = repr(verificar_evidencia(datos, foto()))
    assert NUMERO not in texto
    assert "31.999.000" not in texto
