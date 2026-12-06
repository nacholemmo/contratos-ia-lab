# contratos-ia-lab

Servicio de IA **sin estado** que **arma legajos de alquiler a partir de fotos**, construido
como laboratorio de **aprendizaje de AI Engineering** en Python. Lo consumen la app
**Legajos** y el módulo Alquileres de [Avisa](https://avisa.com.ar).

El administrador crea el legajo y le manda a cada participante (inquilino, garante o
propietario) un link con su checklist. Cada persona sube cada documento en su lugar
("Dorso del DNI", "Recibo 1"), y el servicio trabaja **de a un documento**:

- **calidad de la foto** en 1 a 2 segundos, para pedir otra mientras la persona sigue en la
  página;
- **verificación del lugar:** ¿es lo que se pidió acá?;
- **datos extraídos**, cada uno con su evidencia;
- **faltantes y alertas de cruces** (entre documentos, y la relación alquiler/ingresos),
  recalculados con cada documento nuevo.

También acepta fotos desordenadas de todo el legajo, que agrupa y asigna a cada persona y
rol. Ese es un camino secundario.

Funciona en dos etapas con el mismo motor: **evaluación** (antes de firmar: DNI, recibos y
garantías) y **cierre** (se suman el contrato y el seguro). Una persona confirma el legajo
en la app, y lo confirmado se exporta en un formato versionado
([`schemas/`](schemas/)) que puede importar cualquier sistema.

Para medir todo eso, un **generador sintético** determinístico arma legajos fotografiados,
mezclados o cargados por lugar, con su ground truth: calidad de cada foto, lugares
equivocados, faltantes y alertas esperadas.

La interfaz es una **API HTTP** mínima, que Legajos llama desde una Supabase Edge
Function, y un servidor **MCP** propio con las mismas funciones, que usan el backend de
Avisa y Claude. Para aprender, el repo suma un agente con LangGraph para los casos
ambiguos de la carga mezclada.

## Principios

- **Sin estado:** no guarda documentos ni su contenido, tampoco en logs. Los cruces se
  recalculan sobre los datos que la app reenvía en cada llamada.
- **La IA sugiere, una persona confirma.** Los cruces y los cálculos de dinero y fechas los
  hace código determinístico, nunca un LLM.
- **Los documentos son texto no confiable** (prompt injection).
- **Solo datos sintéticos** en el repo (Ley 25.326).

## Estado

Ver la hoja de ruta en [docs/roadmap.md](docs/roadmap.md), el registro de cada paso en
[docs/progreso.md](docs/progreso.md) y las decisiones en [docs/adr/](docs/adr/).

## Stack

Python 3.12 · workspace de [uv](https://docs.astral.sh/uv/) · pydantic · pytest · ruff.

```bash
uv sync
uv run pytest
```

## Licencia

[MIT](LICENSE)
