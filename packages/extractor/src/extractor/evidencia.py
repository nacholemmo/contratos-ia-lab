"""Verificación determinística de la evidencia: ¿la cita que devolvió el modelo es real?

El modelo devuelve cada dato con un fragmento "copiado literal" y su página. Que sea literal
lo dice el modelo: si alucina un dato, puede alucinar también la cita. Acá se comprueba con
código, sin LLM:

1. **La página existe.** La evidencia cita la numeración del mensaje ("Página 1", "Página
   2", ...), que corre por todo el documento: es el índice en `Documento.paginas`, no
   `Pagina.numero` (que es la página dentro de su archivo).
2. **El valor está en su fragmento.** `numero = "30123456"` tiene que aparecer en
   `"30.123.456"`. Compara dos salidas del modelo entre sí, así que sirve también en fotos.
3. **El fragmento está en la página**, solo si la página tiene capa de texto (PDF digital).
   En una foto no hay contra qué buscarlo: el dato queda marcado como no verificable, que
   es informativo, no un error (ADR 0001, decisión abierta de la Fase 4, resuelta así).

Lo que no se verifica no se descarta: queda con una advertencia y una persona lo revisa.
Las advertencias llevan el campo y el código, nunca el valor ni el fragmento: se pueden
loguear sin filtrar datos del documento.
"""

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum, StrEnum
from typing import Any

from pydantic import BaseModel

from core.models import Evidencia
from extractor.documento import Documento

SUFIJO = "_evidencia"
# Meses como se imprimen en el DNI ("17 MAY 1990"). Propios y no `%b`, que depende del
# locale del sistema donde corra el servicio.
MESES = ("ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SEP", "OCT", "NOV", "DIC")


class CodigoAdvertencia(StrEnum):
    PAGINA_INEXISTENTE = "pagina_inexistente"  # cita una página que el documento no tiene
    VALOR_NO_RESPALDADO = "valor_no_respaldado"  # el valor no aparece en su propio fragmento
    EVIDENCIA_NO_ENCONTRADA = "evidencia_no_encontrada"  # PDF con texto y el fragmento no está
    EVIDENCIA_NO_VERIFICABLE = "evidencia_no_verificable"  # foto: no hay texto contra qué buscar


@dataclass(frozen=True)
class Advertencia:
    """Algo de un dato que una persona tiene que mirar. Sin el valor ni el fragmento."""

    campo: str
    codigo: CodigoAdvertencia


def evidencias(datos: BaseModel) -> Iterator[tuple[str, Any, Evidencia]]:
    """Cada dato con evidencia: (campo, valor, evidencia), en el orden del modelo.

    Solo el primer nivel, que es donde la ponen DNI, recibo, título y caución. Un dato null
    con evidencia, o uno con valor y sin evidencia, es cosa de las advertencias del paso 6.
    """
    for campo, valor in datos:
        if campo.endswith(SUFIJO) or valor is None:
            continue
        evidencia = getattr(datos, f"{campo}{SUFIJO}", None)
        if isinstance(evidencia, Evidencia):
            yield campo, valor, evidencia


def normalizar(texto: str) -> str:
    """Forma comparable de un texto: el modelo copia "literal", pero no byte por byte.

    - NFKC: unifica variantes de un mismo carácter (ligaduras, espacios raros de los PDF).
    - casefold: mayúsculas y minúsculas dan igual ("GÓMEZ" y "Gómez").
    - Los espacios, saltos de línea y tabulaciones seguidos cuentan como uno: la capa de
      texto de un PDF corta las líneas donde quiere.
    Los acentos se conservan: "Pérez" y "Perez" pueden ser dos personas.
    """
    texto = unicodedata.normalize("NFKC", texto).casefold()
    return re.sub(r"\s+", " ", texto).strip()


def contiene(texto: str, fragmento: str) -> bool:
    return normalizar(fragmento) in normalizar(texto)


def formas_impresas(valor: Any) -> list[str]:
    """Las formas en que `valor` puede aparecer impreso en un documento.

    `valor` es lo que quedó en el modelo de core después de validar: un `str` (número de
    DNI sin puntos, apellido, domicilio), un `date`, un `Enum` (como `Sexo`) o un `Decimal`
    (montos, en el recibo). `valor_respaldado` busca cualquiera de estas formas dentro del
    fragmento, ya normalizadas, así que no hace falta variar mayúsculas ni espacios.
    """
    # Enum antes que str: `Sexo` es un StrEnum, y `str(Sexo.F)` daría "F" igual, pero
    # `.value` deja claro qué se busca.
    if isinstance(valor, Enum):
        return [str(valor.value)]
    if isinstance(valor, date):
        return [
            f"{valor:%d/%m/%Y}",
            f"{valor.day:02d} {MESES[valor.month - 1]} {valor.year}",
            valor.isoformat(),
        ]
    if isinstance(valor, Decimal):
        # "1,234,567.89" → "1.234.567,89": intercambia los dos separadores de una vez.
        argentino = f"{valor:,.2f}".translate(str.maketrans(",.", ".,"))
        return [argentino, f"{valor:.2f}"]
    texto = str(valor)
    formas = [texto]
    if texto.isdigit() and len(texto) in (7, 8):  # DNI: con o sin puntos de miles
        formas.append(f"{int(texto):,}".replace(",", "."))
    if texto.isdigit() and len(texto) == 11:  # CUIT o CUIL: con o sin guiones
        formas.append(f"{texto[:2]}-{texto[2:10]}-{texto[10]}")
    return formas


def valor_respaldado(valor: Any, fragmento: str) -> bool:
    """Si alguna forma impresa del valor aparece dentro del fragmento."""
    return any(contiene(fragmento, forma) for forma in formas_impresas(valor))


def verificar_evidencia(datos: BaseModel, documento: Documento) -> list[Advertencia]:
    """Las advertencias de evidencia de un documento extraído, en el orden de los campos.

    Un dato tiene a lo sumo una: el primer chequeo que falla, del más grave al informativo.
    """
    advertencias: list[Advertencia] = []
    for campo, valor, evidencia in evidencias(datos):
        codigo = _verificar(valor, evidencia, documento)
        if codigo is not None:
            advertencias.append(Advertencia(campo, codigo))
    return advertencias


def _verificar(valor: Any, evidencia: Evidencia, documento: Documento) -> CodigoAdvertencia | None:
    if not 1 <= evidencia.pagina <= len(documento.paginas):
        return CodigoAdvertencia.PAGINA_INEXISTENTE
    if not valor_respaldado(valor, evidencia.texto):
        return CodigoAdvertencia.VALOR_NO_RESPALDADO
    texto = documento.paginas[evidencia.pagina - 1].texto
    if texto is None:
        return CodigoAdvertencia.EVIDENCIA_NO_VERIFICABLE
    if not contiene(texto, evidencia.texto):
        return CodigoAdvertencia.EVIDENCIA_NO_ENCONTRADA
    return None
