# Roadmap — contratos-ia-lab

Alcance desde el 2026-12-06 ([ADR 0002](adr/0002-carga-por-participante.md), que ajusta el
[ADR 0001](adr/0001-reenfoque-a-legajos.md)): este repo es el **servicio de IA sin estado
que arma legajos de alquiler a partir de fotos**.

La app que lo consume es **Legajos** (Angular y Supabase); también puede usarlo el backend
de Avisa. Esa app le manda a cada participante un **link con su checklist**, y cada persona
sube cada documento **en su lugar** ("Dorso del DNI", "Recibo 1").

El procesamiento es **incremental**:
- Con cada documento, el servicio:
  - chequea la calidad en 1 a 2 s;
  - verifica que sea lo que se pidió en ese lugar;
  - extrae los datos con evidencia.
- Con los datos ya extraídos, recalcula los **cruces y los faltantes**.

La app guarda todo y una persona lo confirma. Lo confirmado se exporta en un formato
versionado.

La **carga mezclada** (fotos desordenadas que sube el administrador, ADR 0001) sigue
existiendo como camino secundario.

Historia del alcance:
- **2026-10-18:** servicio de IA del módulo Alquileres de Avisa (contratos).
- **2026-10-22:** interfaz MCP, agente con LangGraph y repo público.
- **2026-11-07:** legajos a partir de fotos (ADR 0001).
- **2026-12-06:** carga por participante y procesamiento incremental (ADR 0002).

Calendario:
- **Diciembre:** Fase 4.
- **Enero:** Fases 5, 6 y 7.
- **Febrero:** Fases 8 y 9.
- **Marzo:** Fases 10 y 11.
- **Abril:** Fases 12 y 13.
- **Después:** el camino secundario y la fase opcional.

Recursos: [Scrimba] = AI Engineer Path de Scrimba · [Path] = Path autodidacta: AI Engineer.

## El legajo en dos etapas
- **Etapa 1, evaluación** (antes de firmar): DNI, recibos de sueldo y garantía (título o
  caución) del inquilino y de los garantes. La inmobiliaria manda el alquiler propuesto y
  el servicio calcula la relación alquiler/ingresos. **Es la prioridad.**
- **Etapa 2, cierre:** se suman el contrato y el seguro, cruzados contra el legajo.

El motor es el mismo para las dos; cambian el checklist y los cruces.

## Cómo entran los documentos
- **Por lugar (camino principal):** cada foto llega con su participante, su rol y su ítem
  del checklist. La asignación viene dada por el link. El servicio verifica que la foto
  corresponda al ítem, y no la agrupa ni la asigna.
- **Mezclada (camino secundario):** el administrador sube fotos desordenadas. El servicio
  las reparte en lugares (clasifica, agrupa y asigna) y desde ahí sigue el camino
  principal.

## Principios del servicio
- **Sin estado:** no guarda documentos ni su contenido, tampoco en logs. Entran fotos, sale
  un resultado sugerido, y no queda nada (tampoco lo que se bajó de una URL).
- **Incremental sin guardar estado:** cada documento se procesa solo. Los cruces y los
  faltantes son funciones puras sobre los datos extraídos que la app reenvía en cada
  llamada. Procesar los documentos de a uno, en cualquier orden, da lo mismo que
  procesarlos todos juntos.
- **Rápido donde la persona espera:** el chequeo de calidad responde en 1 a 2 s con código
  local. El LLM interviene solo si queda en duda.
- **Datos sugeridos:** todo lo extraído es una sugerencia con evidencia (fragmento, foto o
  página). La confirmación la hace una persona en la app que consume el servicio.
- **Documentos no confiables:** el texto de un documento es dato, nunca instrucción
  (prompt injection).
- **Cruces y cuentas con código:** las alertas, los faltantes y la relación
  alquiler/ingresos los calcula código determinístico sobre los datos extraídos. El LLM
  extrae; no compara ni calcula.
- **Referencias controladas:** los documentos llegan en el pedido, por ruta (dentro de una
  carpeta permitida) o por URL firmada de un host permitido; nada más.
- **Sintético y marcado:** el repo solo tiene datos sintéticos (Ley 25.326) y todo lo
  generado viene marcado como sintético.
- **Determinismo donde se puede:** el generador no usa LLM. Con la misma semilla sale el
  mismo legajo, y un modo nuevo no cambia los bytes de los existentes.

## Fuera de este repo
En la app que consume el servicio (Legajos o Avisa) quedan:
- la base de datos, el multi-tenant, los usuarios y el login;
- los links por participante;
- el almacenamiento de los documentos y de los datos extraídos;
- la revisión y la confirmación del legajo.

Fuera del producto (ADR 0001): aumentos, calendario de vencimientos, cartera, avisos,
cobranza, liquidaciones y asistente sobre la cartera. Si existen, serán otra app que
importa el `LegajoExport`. El fine-tuning también queda afuera por ahora.

RAG: no hace falta para extraer ni para armar el legajo, porque cada documento entra
entero en el contexto. El RAG sobre normativa queda como fase opcional al final.

## Paquetes
- `packages/core`: modelos pydantic (documentos, checklist, legajo sugerido, export y
  ground truth).
- `packages/synthetic`: generador de legajos (en PDF, fotografiados y por lugar) y de
  contratos.
- `packages/extractor`: un documento por vez (calidad de foto, verificación del lugar,
  clasificación y extracción).
- `packages/legajo`:
  - cruces, faltantes y relación alquiler/ingresos, como funciones puras;
  - agrupación y asignación de la carga mezclada (camino secundario).
- `packages/evals`: evaluaciones contra el generador.
- `packages/api`: API HTTP mínima para la Edge Function de Legajos.
- `packages/mcp`: servidor MCP con las mismas funciones, para Claude y el backend de Avisa.
- `packages/agent`: agente con LangGraph, cliente del servidor MCP (camino secundario).
- `packages/normativa`: RAG sobre el Código Civil y el DNU 70/2023 (opcional).
- `schemas/`: JSON Schema publicados y versionados:
  - `legajo.v1.json`, el legajo sugerido;
  - `legajo-export.v1.json`, el legajo confirmado;
  - los contratos de la API.

`core`, `synthetic`, `extractor`, `legajo` y `evals` forman el servicio sin estado. `api` y
`mcp` son dos puertas a las mismas funciones. `agent` y `normativa` lo consumen; el
servicio no depende de ellos.

## Fase 0 — Setup del laboratorio ✅
Objetivo: monorepo listo para trabajar.
Conceptos: uv, workspaces, lockfiles, lint, tests.
Pasos:
1. ✅ Instalar uv y fijar Python 3.12 (uv python pin). Heredado de facturas-ai-lab.
2. ✅ git init y .gitignore (data/, .env, .venv). Heredado de facturas-ai-lab.
3. ✅ Workspace: pyproject.toml raíz con [tool.uv.workspace]. Heredado de facturas-ai-lab.
4. ✅ ruff y pytest como dependencias de desarrollo, configurados en el pyproject raíz (excluir archive/).
5. ✅ Modelos pydantic en core: Persona, Propiedad, Contrato, Evidencia y Documento.
6. ✅ Primeros tests: un Contrato válido; CUIT con dígito verificador inválido rechazado; dinero como Decimal.
Terminado cuando: uv sync funciona en limpio, uv run pytest pasa y ruff no reporta errores.

## Fase 1 — Generador sintético (packages/synthetic) ✅
Objetivo: `generate_contract(seed) -> (pdf, Contrato)` determinístico, con casos difíciles.
Recursos: [Path] semana 1 (fundamentos de LLMs, para entender qué le va a costar al extractor).
Conceptos: datos sintéticos, ground truth, semillas y reproducibilidad, variación controlada.
Pasos:
1. ✅ Datos falsos coherentes con Faker (es_AR) y una semilla: personas con DNI y CUIT
   válidos (el CUIT derivado del DNI), direcciones, fechas y montos coherentes entre sí.
   Sale un `Contrato` que valida.
2. ✅ Plantillas con Jinja2 y variantes de redacción: índice (IPC, ICL, Casa Propia, UVA,
   dólares, monto fijo), frecuencia (3, 4, 6, 12 meses), depósito, rescisión y
   expensas. La misma información, redactada de formas distintas. Montos en números,
   en letras o en ambos.
3. ✅ Render a PDF de varias páginas con la marca "SINTÉTICO" en cada página. El ground
   truth incluye la evidencia real de cada campo (fragmento y página), porque el
   generador sabe dónde puso cada dato.
4. ✅ Casos difíciles, cada uno etiquetado en el ground truth (`Muestra.casos`), para
   reportar la precisión por caso en la Fase 4. Cada semilla elige sus casos y un test
   puede forzarlos. En tres subpasos:
   - 4a. Etiquetas (`CasoDificil`), datos faltantes (fecha de firma en blanco, persona
     sin DNI ni CUIT, sin código postal; el campo en null en el ground truth) y montos
     solo en letras.
   - 4b. Cláusulas raras: canon escalonado por año, seguro de caución como garantía,
     guiones de relleno `.-----`, destino comercial para locales y oficinas, y una
     cláusula más larga que una página.
   - 4c. Escaneo torcido: páginas como imagen, con rotación, ruido y aspecto de
     fotocopia, sin capa de texto.
5. ✅ Documentos complementarios simples: DNI, recibo de sueldo, garantía y seguro. Sus
   modelos pydantic se agregan a core, con evidencia por campo gemelo (como `Contrato`).
   Se generan como un legajo coherente con el contrato de la misma semilla, para poder
   evaluar cruces (¿el DNI coincide con el del contrato?). Sin imitar el diseño de
   documentos oficiales: mismos datos, presentación propia y marca SINTÉTICO. En tres subpasos:
   - 5a. Modelo `DNI` y ficha de una página por cada parte del contrato.
   - 5b. Recibo de sueldo del inquilino: empleador inventado con CUIT válido, período,
     bruto, descuentos y neto coherentes con el alquiler.
   - 5c. Garantía (título del garante o póliza de caución, según el caso de 4b) y seguro
     del inmueble, con vigencia coherente con el plazo.
6. ✅ CLI: `uv run --package synthetic generate --n 50 --seed 42 --out data/synthetic/`,
   que escribe cada PDF con su JSON de ground truth.
Terminado cuando: hay 50 contratos y sus complementarios con su JSON; un test verifica
que cada JSON valida contra su modelo y otro que la misma semilla produce el mismo
contrato (mismos datos y mismo PDF).

## Fase 2 — Clasificación de documentos (packages/extractor) ✅
Objetivo: documento → tipo (contrato, DNI, recibo de sueldo, garantía, seguro u otro).
Recursos: [Scrimba] Intro to AI Engineering + Multimodality · [Path] semana 2.
Sin cambios por el reenfoque (ADR 0001): se cierra con el set de PDFs actual. La
clasificación de fotos (con `otro` y el lado del DNI) se mide en la Fase 7 (verificación del lugar) y en S1.
Conceptos: APIs de LLM, texto extraído vs. visión, tokens y costos, métricas de clasificación.
Pasos:
1. ✅ Llamada mínima a la API con el SDK oficial; registrar tokens, costo y latencia (sin
   registrar el contenido del documento).
2. ✅ Entrada del documento: texto extraído del PDF vs. imágenes de las páginas. Comparar
   calidad y costo, incluyendo los escaneos torcidos.
3. ✅ Comparar 4 enfoques: reglas, LLM zero-shot, few-shot y embeddings + regresión logística.
4. ✅ Métricas sobre el set sintético: accuracy, F1 por clase, matriz de confusión, costo y latencia.
Terminado cuando: hay una tabla comparativa de los 4 enfoques y un clasificador elegido
con su justificación.


## Fase 3 — Legajo fotografiado en el generador (packages/synthetic) ✅
Objetivo: `generate_legajo(seed, modo, etapa) -> (fotos, LegajoEsperado)` determinístico,
con el desorden de la vida real y su ground truth.
Conceptos: augmentación realista, ground truth de estructura (no solo de campos),
inconsistencias inyectadas y etiquetadas, set sorteado y forzado.
Pasos:
1. ✅ Ground truth del legajo en core: `LegajoEsperado`, con la agrupación (foto →
   documento), la asignación (documento → persona y rol), las fotos descartadas con su
   motivo, los faltantes y las alertas esperadas.
2. ✅ DNI en frente y dorso: dos fichas de presentación propia (el dorso con el domicilio y
   los datos de emisión), sin imitar el diseño oficial ni su código de barras. La
   evidencia indica la foto (el lado) donde está cada dato.
3. ✅ Modo "legajo fotografiado": cada página como foto de celular, con perspectiva, sombra,
   brillo desparejo, desenfoque, recorte de bordes y fondo. JPG con rotación EXIF y
   nombres que no dicen nada (`IMG_4821.jpg`). Dos niveles (leve y fuerte) y alguna foto
   ilegible a propósito. Reutiliza `scan.py` y `Source`.
4. ✅ Modo "legajo sin contrato" (etapa 1): DNI de inquilinos y garantes, los últimos 3
   recibos por inquilino (y recibos de garantes, como pasa en la realidad) y título o
   caución. El alquiler propuesto sale del contrato de la semilla, que no se entrega. Modo
   "cierre" (etapa 2): suma el contrato y el seguro.
5. ✅ Desorden: fotos mezcladas (orden sorteado), duplicadas (la misma foto, o el mismo
   documento sacado dos veces) e intrusas de clase `otro` (sintéticas: una factura de un
   servicio, una captura de chat, una foto sin documento).
6. ✅ Inconsistencias inyectadas y etiquetadas (`Inconsistencia`, como `CasoDificil`), cada
   una con la alerta que el servicio debería levantar: recibo de otra persona, CUIL que no
   corresponde al DNI, DNI vencido, recibo viejo, neto que no cierra, titular del título
   que no es el garante, caución más corta que el plazo, ingreso insuficiente y documento
   faltante. Set sorteado y set forzado por inconsistencia.
7. ✅ CLI: `generate --modo fotografiado --etapa evaluacion`, con el manifest de casos e
   inconsistencias.
Terminado cuando: hay 50 legajos fotografiados de etapa 1 con su `LegajoEsperado` y un set
forzado por inconsistencia; la misma semilla da los mismos bytes; un test verifica que
cada inconsistencia inyectada tiene su alerta en el ground truth; y una muestra de fotos
se revisó a ojo.

## Fase 4 — Extracción por documento, con evidencia (packages/extractor)
Objetivo: un documento (una o más fotos, o un PDF) y **su tipo** → campos de su modelo
pydantic, evidencia por campo y advertencias. Vale para DNI, recibo de sueldo, título y
caución. En la carga por lugar, el tipo sale del ítem del checklist.
Ajustada por el ADR 0002: el tipo llega como dato y los pasos no cambian de número.
Conceptos: salidas estructuradas, validación y reintentos, entrada multimodal, ruteo por
tipo, prompt injection.
Pasos:
1. ✅ Entrada de fotos: JPG, PNG y HEIC además de PDF; convertir HEIC, enderezar según EXIF y
   reducir a 1568 px de lado largo. Un documento puede ser varias fotos (frente y dorso).
2. ✅ Esquema de extracción derivado de los modelos de core, sin los campos internos (ids)
   para que el LLM no los invente.
3. ✅ Extracción estructurada del DNI (frente y dorso juntos) con evidencia por campo;
   validación con pydantic y reintento pasando el error al modelo.
4. ✅ Verificación determinística de la evidencia:
   - en un PDF, el fragmento tiene que aparecer en la página indicada;
   - en una foto, que no tiene capa de texto, hay que decidir qué se verifica.
   Si no se verifica, el dato queda con una advertencia.
5. ✅ Extractores de recibo de sueldo, título y caución. En la carga por lugar, el subtipo de
   la garantía viene del ítem del checklist; en la carga mezclada lo decide la
   clasificación (S1).
6. Advertencias por documento: dato sin evidencia, dato faltante, valores incoherentes
   (neto que no cierra).
7. Defensa contra prompt injection: el documento va como dato delimitado, nunca como
   instrucción; casos sintéticos con instrucciones escondidas.
8. Medir cuánto pierde la extracción con foto respecto del PDF.
Terminado cuando: `extract(documento, tipo)` devuelve campos, evidencia y advertencias
para DNI, recibo, título y caución, en PDF y en foto, con tests sobre documentos
sintéticos.

## Fase 5 — Carga por lugar en el generador (packages/synthetic)
Objetivo: `generate_legajo(seed, modo=por_lugar, etapa)` → fotos etiquetadas con su
participante y su ítem del checklist, con su ground truth. Sin cambiar los bytes de las
semillas existentes.
Conceptos: ground truth de la carga, compatibilidad hacia atrás de un dataset, regresión
por hash.
Pasos:
1. Test de regresión de bytes. Antes de tocar el generador, se guardan en el repo los
   hashes de una muestra de semillas de los modos existentes: PDF y fotografiado, sorteado
   y forzado. El test falla si cualquier cambio de esta fase los mueve.
2. Modelos en core:
   - `Checklist`: ítems por participante, rol y etapa, como "Frente del DNI", "Dorso del
     DNI" o "Recibo 1". Es la forma de los requisitos de la Fase 8.
   - `CargaEsperada`: cada foto con su participante, su ítem y su nivel (leve, fuerte o
     ilegible).
3. Modo "por lugar": las fotos del legajo fotografiado sin mezclar ni renombrar, cada una
   en su ítem. El azar nuevo sale de sub-fuentes propias (`Source.derive("lugar:…")`).
4. Inconsistencia "foto en el lugar equivocado" (por ejemplo, un recibo donde va el dorso
   del DNI), con su alerta esperada. Decidir si entra en el enum `Inconsistencia` o en uno
   propio: el sorteo recorre ese enum y el set forzado arma una carpeta por valor.
5. CLI: `generate --modo por-lugar --etapa evaluacion`, con set sorteado y forzado.
Terminado cuando:
- hay 50 legajos por lugar de etapa 1 con su ground truth y un set forzado de lugares
  equivocados;
- el test de bytes de las semillas existentes pasa sin cambios;
- un test verifica que cada lugar equivocado tiene su alerta.

## Fase 6 — Calidad de foto (packages/extractor)
Objetivo: `check_quality(foto) -> Calidad`, que devuelve ok, dudosa o ilegible, con un
motivo para pedir otra foto. Tiene que responder en 1 a 2 s, mientras la persona sigue en
la página.
Conceptos: visión por computadora clásica, umbrales calibrados, cascada de lo barato a lo
caro, presupuesto de latencia.
Pasos:
1. Métricas locales, sin LLM y con Pillow y numpy, cada una medida con su latencia:
   - nitidez, con la varianza del Laplaciano;
   - tamaño y resolución;
   - exposición, con el histograma (foto oscura o quemada);
   - si alcanza, el recorte del documento.
2. Calibrar los umbrales contra los niveles del generador (leve, fuerte e ilegible): la
   distribución de cada métrica por nivel, los cortes y la zona de duda.
3. Cascada: lo claro se decide en local y lo dudoso va al LLM (Haiku, con la foto
   reducida). El LLM tiene un timeout; si no llega, la foto queda como "dudosa".
4. Motivo accionable para la persona: "está borrosa", "está oscura", "se cortó un borde".
5. Medición:
   - matriz de confusión contra los niveles;
   - latencia p50 y p95 del chequeo local y de la cascada;
   - costo por foto.
Terminado cuando:
- el chequeo local tiene precisión y recall reportados para "ilegible" sobre el set por
  lugar;
- su p95 queda por debajo de 1 s;
- la cascada con LLM está medida en aciertos, latencia y costo.

## Fase 7 — Verificación del lugar (packages/extractor)
Objetivo: `verify_place(documento, item) -> Verificacion`, que responde si es lo que se
pidió en ese lugar: coincide, no coincide (con el tipo que parece ser) o dudoso.
Conceptos: clasificación como verificación (pregunta cerrada en vez de abierta), costo del
falso positivo y del falso negativo.
Pasos:
1. Reusar el clasificador de la Fase 2, sumando `otro` y el lado del DNI (frente o dorso),
   con el ítem esperado como dato.
2. Decidir si la verificación va en una llamada aparte o en la misma que la extracción, por
   costo, por latencia y por qué pasa cuando no coincide.
3. Alerta de "foto en el lugar equivocado" con evidencia: qué se pidió y qué parece ser.
4. Medición sobre el set de lugares equivocados de la Fase 5: precisión y recall de "no
   coincide", desglosados por tipo de confusión (recibo por DNI, frente por dorso, `otro`).
Terminado cuando: hay una tabla de la verificación sobre el set por lugar, con costo y
latencia por documento, y el lugar equivocado levanta su alerta.

## Fase 8 — Cruces y faltantes incrementales (packages/legajo)
Objetivo:
`cross_check_legajo(participantes, datos_extraidos, checklist, etapa, alquiler_propuesto) -> Legajo`,
una función pura que se recalcula con cada documento nuevo. También el formato de export
del legajo confirmado.
Conceptos: funciones puras, cálculo incremental contra cálculo por lotes, reglas
determinísticas, contratos de datos versionados, property-based testing.
Pasos:
1. Modelos en core: `Legajo`, `Faltante` y `Alerta` (código, severidad y la evidencia de
   los dos lados del cruce), con `schema_version`. JSON Schema publicado en
   `schemas/legajo.v1.json`, para generar los tipos de las apps.
2. Cruces determinísticos sobre datos extraídos: una regla por alerta de la Fase 3, con la
   persona y el rol que vienen del link. Relación alquiler/ingresos con `Decimal`.
3. Faltantes por participante contra el checklist de la Fase 5, que llega en cada llamada
   (sin estado). Un cruce al que le faltan datos queda "pendiente", no "ok".
4. Incremental igual a por lotes: un test con Hypothesis procesa los documentos de un
   legajo de a uno y en cualquier orden, y llega al mismo `Legajo` que con todos juntos.
5. `LegajoExport`, separado del `Legajo` sugerido:
   - solo datos confirmados, sin scores ni alertas internas, con `schema_version` semver;
   - lo arma la app que consume el servicio con lo confirmado (ADR 0001); acá viven el
     modelo, el schema y el ejemplo;
   - publicado en `schemas/legajo-export.v1.json`;
   - documentado campo por campo en `schemas/legajo-export.md`, generado desde las
     `description` para que no se desactualice;
   - con un ejemplo generado desde una semilla sintética.
6. Reglas de compatibilidad (`schemas/COMPATIBILIDAD.md`):
   - parche si cambian solo las descripciones;
   - menor si se agrega un campo opcional;
   - mayor si se renombra, se quita, se cambia un tipo o un campo pasa a obligatorio. Una
     versión mayor es un archivo nuevo (`v2.json`) y el anterior se mantiene.
   Un test falla si el schema generado difiere del publicado sin subir la versión, o si
   una versión menor quita algo o lo vuelve obligatorio.
Terminado cuando:
- los cruces y los faltantes de los 50 legajos por lugar coinciden con su ground truth,
  calculados desde los datos esperados (sin LLM);
- el test de incremental igual a por lotes pasa;
- los dos schemas validan sus ejemplos;
- el test de compatibilidad falla con un cambio de schema sin versión nueva.

## Fase 9 — API HTTP mínima (packages/api)
Objetivo: la app Legajos llama al servicio desde una Supabase Edge Function para chequear
la calidad, verificar y extraer un documento, y calcular cruces y faltantes.
Conceptos: contratos de API versionados, autenticación servicio a servicio, límites y
timeouts, HTTP sin estado.
Pasos:
1. FastAPI con tres endpoints:
   - `POST /v1/calidad`;
   - `POST /v1/documentos`: verificación del lugar y extracción, con el ítem esperado;
   - `POST /v1/legajo/cruces`: cruces y faltantes.
   Contratos de entrada y salida pydantic con `schema_version`, publicados en `schemas/`
   con las reglas de compatibilidad de la Fase 8.
2. Cómo llegan los documentos: bytes en el pedido o URL firmada de Supabase Storage, de un
   host permitido. Hay que decidirlo; con URL valen las defensas contra SSRF de la
   Fase 11.
3. Token de servicio (comparación en tiempo constante, desde `.env`), límites de tamaño y
   de cantidad, timeouts y errores sin contenido.
4. Sin estado: los documentos solo viven en memoria durante el pedido, y los logs llevan
   tipo, tamaño, tiempos y errores. Tests que lo verifican.
5. Latencia de `/v1/calidad` medida de punta a punta contra el presupuesto de 1 a 2 s.
6. Prueba de integración con Supabase local: una Edge Function de ejemplo
   (`supabase functions serve`) llama a la API con los tipos TypeScript generados desde
   `schemas/`.
Terminado cuando:
- los tests de la API pasan (auth, límites, contratos y sin estado);
- la Edge Function de ejemplo procesa un legajo sintético por lugar, documento por
  documento;
- el resultado coincide con el de procesarlo todo junto.

## Fase 10 — Evaluaciones contra el generador (packages/evals)
Objetivo: saber cuán bien el servicio chequea, verifica, extrae y cruza, y detectar
regresiones.
Recursos: [Path] semana 5.
Conceptos: ground truth, métricas por campo y de estructura, comparación normalizada,
evals de regresión, tracing.
Pasos:
1. Comparadores por tipo de campo: exacto (CUIT, fechas), numérico (montos como
   Decimal), texto normalizado (nombres, direcciones).
2. Precisión por campo y por tipo de documento, con desglose por caso difícil y por
   calidad de foto. Set sorteado y forzado por separado.
3. Evaluación de la evidencia: ¿el fragmento y la foto o página coinciden con los del
   generador?
4. Calidad de foto: aciertos contra los niveles del generador (leve, fuerte e ilegible) y
   latencia p50 y p95, en local y con la cascada.
5. Verificación del lugar: precisión y recall de "no coincide", por tipo de confusión.
6. Faltantes y alertas: precisión y recall por código contra lo esperado, con desglose por
   inconsistencia inyectada. Una alerta perdida cuesta más que una de más: reportar el
   recall aparte.
7. Cruces incrementales con los datos extraídos (no los esperados): en todos los legajos,
   procesar de a uno y en orden sorteado da lo mismo que procesar todo junto.
8. Robustez: tasa de éxito de los casos con prompt injection.
9. Costo y latencia por documento y por legajo; reporte en Markdown.
10. Tracing con Langfuse: cada llamada deja su traza (llamadas al LLM, tokens, costo y
    latencia), sin contenido de documentos reales.
11. Comparar dos modelos o dos prompts sobre el mismo set y documentar cuál gana y por qué.
12. Set chico de regresión que corre en CI.
Terminado cuando:
- un comando genera el reporte: calidad, verificación del lugar, campos, evidencia,
  faltantes, alertas, incremental contra por lotes, y costo y latencia por documento y
  por legajo;
- hay una comparación documentada de dos modelos o prompts;
- el set de regresión corre en CI.

## Fase 11 — Servidor MCP (packages/mcp)
Objetivo: Claude y el backend de Avisa usan el servicio por MCP, con las mismas funciones
que la API.
Recursos: [Scrimba] Model Context Protocol · Anthropic Academy: Introduction to MCP.
Conceptos: MCP (tools, esquemas, transportes), cliente vs. servidor, autenticación
servicio a servicio, SSRF.
Pasos:
1. Servidor mínimo con una tool, probado desde Claude Code (transporte stdio).
2. Referencias: `{ruta}` dentro de una carpeta permitida o `{url}` firmada. Las
   condiciones de la URL:
   - solo https y hosts permitidos desde `.env`;
   - sin seguir redirecciones a otro host y sin IPs privadas;
   - con límite de tamaño y de cantidad, timeout y control del tipo de contenido.
   Un test por rechazo.
3. Tools `check_quality`, `extract_document(referencia, item)` y `cross_check_legajo`, con
   `outputSchema` igual a los contratos de la API.
4. Tool `generate_synthetic_legajo(seed, modo, etapa)`, con el modo por lugar: fotos y
   ground truth, marcados como sintéticos.
5. Transporte Streamable HTTP con token de servicio (comparación en tiempo constante,
   desde `.env`).
6. Sin estado: los documentos (también los bajados por URL) solo viven en memoria durante
   la llamada; logs sin contenido. Tests que lo verifican.
7. Cliente de prueba que simula al backend de Avisa, y guía para conectarlo desde NestJS,
   con los tipos TypeScript generados desde `schemas/`.
Terminado cuando:
- los tests del servidor pasan (auth, referencias rechazadas, semilla reproducible y logs
  sin contenido);
- las tools funcionan desde Claude Code y desde el cliente de prueba.

## Fase 12 — Etapa 2: cierre con contrato y seguro
Objetivo: el mismo procesamiento incremental con `etapa=cierre`.
Conceptos: documentos largos, cruces entre etapas.
Pasos:
1. Extracción del contrato (generador y ground truth ya hechos en la Fase 1) y del seguro.
2. Ítems del checklist de cierre y modo por lugar del generador para la etapa 2.
3. Cruces contra el legajo:
   - las partes del contrato contra las personas del legajo (nombre y DNI);
   - el alquiler del contrato contra el propuesto;
   - la garantía del contrato contra la del legajo;
   - el seguro contra el inicio y la ubicación del contrato.
4. Métricas de la etapa 2 en el reporte de la Fase 10.
Terminado cuando: `cross_check_legajo(etapa=cierre)` da las alertas y los faltantes de los
legajos de cierre sintéticos, y el reporte de evals suma la etapa 2.

## Fase 13 — Deploy y LLMOps
Objetivo: la API y el servidor MCP corren en un entorno al que solo llegan las apps que los
consumen (la Edge Function de Legajos y el backend de Avisa), con los costos y la calidad
a la vista.
Recursos: [Scrimba] Deployment · [Path] semana 7.
Conceptos: contenedores, secretos, control de acceso, versionado de prompts, evals en CI, observabilidad sin datos personales.
Pasos:
1. Imagen Docker reproducible a partir del workspace de uv.
2. Secretos (token de servicio, API key del LLM, hosts permitidos) fuera de la imagen.
3. Acceso: la Edge Function corre en la nube de Supabase, así que el servicio no puede
   quedar solo en una red privada. Decidir entre token con lista de orígenes, túnel o red
   privada, y que no quede expuesto al público.
4. CI/CD que corre los tests, el test de compatibilidad de schemas y el set de regresión
   de evals en cada cambio.
5. Versionado de prompts y modelos: cada resultado registra con qué versión se hizo.
6. Healthcheck y métricas sin contenido de documentos: latencia de calidad, costo y
   latencia por documento y por legajo, y errores.
7. Prueba de punta a punta desde la Edge Function, y post técnico con las decisiones y los
   números.
Terminado cuando:
- el servicio está desplegado;
- un legajo sintético por lugar se procesa de punta a punta desde la Edge Function;
- la latencia, el costo por documento y el costo por legajo están a la vista.

## Camino secundario — carga mezclada (ADR 0001)
Es la carga en la que el administrador sube fotos desordenadas. Va después de la Fase 13,
o antes si la app lo prioriza. Reutiliza todo el camino principal: reparte las fotos en
lugares y desde ahí sigue igual.

### S1 — Armado de fotos mezcladas (packages/legajo)
Objetivo: `build_legajo(referencias, checklist, etapa, alquiler_propuesto) -> Legajo`. Las
fotos mezcladas terminan en lugares (participante e ítem), y después pasan por la
verificación, la extracción y los cruces.
Conceptos: pipelines de documentos, agrupación, resolución de entidades.
Pasos:
1. Clasificación por foto con `otro` y el lado del DNI; duplicados por hash perceptual.
2. Agrupación de fotos en documentos: frente con dorso y páginas de un título juntas;
   recibos de meses distintos, separados.
3. Asignación de cada documento a una persona y su rol, resolviendo entidades por DNI,
   CUIL y nombre normalizado. Los casos dudosos quedan marcados; no se adivinan.
4. Tool MCP `build_legajo` y endpoint en la API, si la app lo pide.
5. Métricas en el reporte de evals:
   - clasificación por foto: F1 por clase, ilegibles y duplicadas detectadas;
   - agrupación: la métrica queda por elegir, más la tasa de documentos perfectos;
   - asignación: porcentaje de documentos con la persona y el rol correctos.
Terminado cuando: `build_legajo` arma los 50 legajos fotografiados de etapa 1 de punta a
punta y el reporte de evals suma la agrupación y la asignación.

### S2 — Agente con LangGraph (packages/agent)
Objetivo: resolver con un agente solo lo que S1 deja ambiguo: la agrupación y la
asignación.
Recursos: [Scrimba] Agents, Context Engineering · [Path] semana 4.
Conceptos: orquestación con estado, herramientas acotadas, human-in-the-loop, agentes
como clientes MCP.
Alcance: el agente no extrae desde cero ni decide cruces, faltantes o la relación
alquiler/ingresos (eso sigue en código). Interviene cuando S1 marca una duda: un dorso sin
frente, dos personas con el mismo apellido, un recibo con el nombre abreviado o un título
con dos titulares.
Pasos:
1. Grafo mínimo en LangGraph con estado tipado.
2. Herramientas vía MCP: ver una foto, volver a extraer un documento, proponer un
   reagrupamiento o una asignación.
3. Si la evidencia no alcanza para resolver la duda, la deja para la persona
   (human-in-the-loop) con la pregunta concreta.
4. Set forzado de legajos ambiguos en el generador.
5. Evals: ¿mejora la agrupación y la asignación sobre el set ambiguo respecto de S1 sin
   agente? ¿Con cuántos pasos y a qué costo?
Terminado cuando: el agente procesa el set ambiguo de punta a punta, con pausa de revisión
en los casos que no resuelve, y un reporte compara agrupación, asignación, pasos y costo
con y sin agente.

## Fase opcional — RAG sobre normativa (packages/normativa)
Fuera del producto (ADR 0001): para aprender y para el portfolio, si queda tiempo. El
servicio no depende de esta fase y `search_normativa` no es parte del MCP del producto.
Recursos: [Scrimba] Embeddings and Vector Databases · [Path] semana 3.
Conceptos: chunking, embeddings, búsqueda vectorial, búsqueda híbrida, reranking, citas.
Pasos:
1. Bajar el capítulo de locación del Código Civil y Comercial y el DNU 70/2023
   (InfoLEG y Boletín Oficial), con scraping responsable y caché.
2. Chunking por artículo (la unidad natural de la ley) e índice de solo lectura.
3. Búsqueda vectorial, después híbrida (vectorial + palabras clave).
4. Reranking de resultados.
5. Respuesta con cita al artículo; si la ley no lo dice, "no encontré" en vez de inventar.
6. Set de preguntas con su artículo correcto y métricas de recuperación y de respuesta,
   midiendo cuánto mejora cada técnica.
Terminado cuando: hay una tabla con la mejora de vectorial → híbrida → reranking sobre el
set de preguntas, y cada respuesta cita su artículo.
