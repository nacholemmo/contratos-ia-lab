# ADR 0002 — Carga por participante y procesamiento incremental

- **Estado:** aceptado
- **Fecha:** 2026-12-06
- **Ajusta:** [ADR 0001](0001-reenfoque-a-legajos.md). El producto sigue siendo armar legajos
  de alquiler a partir de fotos. Cambian cómo entran las fotos, el orden de las fases y la
  interfaz principal.

## Contexto

El ADR 0001 partía de un supuesto: las fotos llegan **todas juntas y desordenadas**, por
WhatsApp o mail, y el servicio las ordena. Por eso el problema central era agrupar y asignar.

La app que va a usar el servicio cambia ese supuesto. Es **Legajos**, un producto aparte con
Angular y Supabase, y suma **links por participante**:

- El administrador crea el legajo y carga a los participantes (inquilino, garante y
  propietario).
- Le manda a cada uno un link propio con su checklist.
- Cada persona sube cada documento **en su lugar** ("Dorso del DNI", "Recibo 1").

Esto cambia lo que hace falta:

- **La asignación viene dada.** El link dice de quién es la foto y el lugar dice qué
  documento es. Ya no hay que agruparla ni asignarla, solo verificar que la foto sea lo
  que se pidió.
- **La respuesta tiene que llegar mientras la persona sigue en la página.** Si la foto está
  borrosa, conviene pedir otra en ese momento y no días después por WhatsApp. El chequeo
  de calidad tiene un presupuesto de 1 a 2 segundos.
- **Los cruces se recalculan con cada documento nuevo.** El legajo se completa de a poco, y
  el administrador quiere ver los faltantes y las alertas al día.
- **La app llama al servicio desde una Supabase Edge Function,** que habla HTTP. Para un
  pedido y su respuesta, una API HTTP es más simple que un cliente MCP.

El backend de Avisa sigue como posible consumidor, por MCP. Las dos apps **conviven**.

Lo construido sirve:
- La extracción de la Fase 4 ya trabaja un documento por vez.
- Los niveles de foto del generador (leve, fuerte e ilegible) son el ground truth de la
  calidad.
- El clasificador de la Fase 2 se convierte en verificador del lugar.

## Decisión

**El camino principal es la carga por participante, con procesamiento incremental.**

1. **Al subir cada documento**, el servicio:
   - chequea la calidad en 1 a 2 s, con código local y, solo si queda en duda, con el LLM;
   - verifica que el documento corresponda al lugar ("¿esto es lo que se pidió acá?");
   - extrae los datos con el tipo ya conocido, con evidencia.
2. **Con cada documento nuevo**, recalcula los cruces y los faltantes sobre los datos ya
   extraídos, que le reenvía la app. Son funciones puras: procesar los documentos de a uno,
   en cualquier orden, da lo mismo que procesarlos todos juntos.

La interfaz principal es una **API HTTP mínima** con tres operaciones: chequear la calidad,
verificar y extraer un documento, y calcular cruces y faltantes. Las entradas y salidas son
contratos pydantic con `schema_version`, publicados en `schemas/`. El **servidor MCP**
expone las mismas funciones para Claude y para el backend de Avisa.

La **carga mezclada** del ADR 0001 (fotos desordenadas que sube el administrador) sigue
existiendo, pero pasa a un **camino secundario**. Ese camino reparte las fotos en lugares y
desde ahí sigue el camino principal. El agente con LangGraph queda dentro de él.

### Lo que no cambia
- Sin estado.
- La IA sugiere y una persona confirma, ahora en la app que consume el servicio.
- Cada dato lleva su evidencia.
- Los documentos son texto no confiable.
- Dinero, fechas y cruces con código determinístico.
- Solo datos sintéticos en el repo.
- El generador es determinístico y no usa LLM.
- El `LegajoExport` versionado.
- Las dos etapas: evaluación y cierre.

### Qué cambia respecto del ADR 0001

| Tema | ADR 0001 | ADR 0002 |
|---|---|---|
| Entrada | Fotos mezcladas de todo el legajo | Cada foto con su participante y su ítem del checklist |
| Problema central | Agrupar y asignar | Calidad al instante, verificar el lugar y cruces incrementales |
| Momento | Todo junto, al final | Documento por documento, a medida que llega |
| Requisitos | Por rol, en cada llamada | Checklist por participante y etapa, en cada llamada |
| Interfaz principal | MCP (`build_legajo`) | API HTTP para la Edge Function; MCP con las mismas funciones |
| Consumidor | Avisa | Legajos (principal) y Avisa |
| Agrupación y asignación | En el camino crítico (Fase 5) | Camino secundario (S1) |
| Agente con LangGraph | Fase 9 | Camino secundario (S2) |

### Renumeración de fases
Las Fases 0 a 4 quedan igual. La 4 sigue en curso, con los mismos pasos. El tipo de
documento ahora llega como dato.

| Antes (ADR 0001) | Ahora (ADR 0002) |
|---|---|
| 4 — Extracción de la etapa 1 | 4 — Extracción por documento (mismos pasos) |
| — | 5 — Carga por lugar en el generador |
| 5, paso 2 (calidad de foto) | 6 — Calidad de foto |
| 5, paso 3 (clasificación por foto) | 7 — Verificación del lugar |
| 5, pasos 1 y 6 a 9 (modelos, cruces, checklist, export) | 8 — Cruces y faltantes incrementales |
| — | 9 — API HTTP mínima |
| 6 — Evaluaciones | 10 — Evaluaciones |
| 7 — Servidor MCP | 11 — Servidor MCP |
| 8 — Etapa 2: cierre | 12 — Etapa 2: cierre |
| 10 — Deploy y LLMOps | 13 — Deploy y LLMOps |
| 5, pasos 3 a 5 (clasificación por foto, agrupación, asignación) | S1 — Armado de fotos mezcladas |
| 9 — Agente con LangGraph | S2 — Agente con LangGraph |

## Consecuencias

**Positivas**
- El problema más difícil del ADR 0001, agrupar y asignar, sale del camino crítico.
- La persona recibe el aviso de "sacala de nuevo" mientras todavía tiene el documento en
  la mano.
- Con el tipo conocido, la extracción usa directamente el prompt y el schema de ese
  documento, sin clasificar antes. Es más barata y falla menos.
- Los cruces como funciones puras se testean sin LLM. Además, "incremental igual a todo
  junto" es una propiedad que se puede verificar con tests.

**Negativas o costos**
- **La latencia pasa a ser un requisito.** Para cumplirlo aparece un componente de visión
  por computadora clásica (nitidez, exposición y tamaño), con umbrales que hay que calibrar.
- **La gente se equivoca de lugar,** así que hay que verificarlo. Un falso "no coincide"
  frustra a quien sube la foto, y uno no detectado ensucia el legajo.
- **Dos puertas a las mismas funciones** (API HTTP y MCP): hay dos contratos que mantener
  alineados.
- **La app guarda los datos extraídos entre llamadas y los reenvía.** La Ley 25.326 rige
  también allá, y el servicio depende de recibir los datos completos.
- **La Edge Function corre en la nube de Supabase.** El servicio no puede quedar solo en
  una red privada; el acceso se resuelve en el deploy.
- **El generador suma un modo,** con riesgo de cambiar los bytes de las semillas
  existentes. Hace falta un test de regresión por hash antes de tocarlo.
- **Las fases se renumeran desde la 5** y el calendario se estira un mes.

**Neutras**
- La carga mezclada no se descarta. S1 la resuelve repartiendo las fotos en lugares y
  reutiliza todo el camino principal.
- La función central deja de ser `build_legajo` (de fotos a legajo) y pasa a ser
  `cross_check_legajo` (de datos extraídos a cruces y faltantes). `build_legajo` queda
  para S1.
- Las Fases 2 y 3 siguen sirviendo tal cual: el clasificador verifica y los niveles de
  foto son ground truth.

## Alternativas consideradas

- **Procesar todo al final, cuando se completa el checklist.** Descartada: pierde el aviso
  de calidad mientras la persona está en la página, que es el mayor ahorro de tiempo.
- **Que el servicio guarde el estado del legajo entre documentos.** Descartada: rompe el
  principio de no guardar estado y suma datos personales a un servicio que no los necesita.
- **Solo MCP, con la Edge Function como cliente.** Posible, pero un cliente MCP en Deno es
  más trabajo, y para un pedido con su respuesta alcanza HTTP.
- **Calidad solo con LLM.** Descartada por latencia y costo: la mayoría de las fotos se
  deciden con una métrica local de milisegundos.

## Decisiones tomadas con este ADR

- **La app guarda los datos extraídos y los reenvía en cada llamada.** El servicio sigue
  sin estado.
- **En la carga por lugar, la persona y el rol vienen del link.** El servicio no los
  infiere.
- **API HTTP antes que MCP,** sobre las mismas funciones. El MCP queda para Claude y el
  backend de Avisa.
- **Calidad en cascada:** primero el chequeo local y el LLM solo en la zona de duda.
- **El modo nuevo del generador no cambia los bytes de las semillas existentes.** El azar
  nuevo sale de sub-fuentes propias y un test con hashes lo controla.
- **Legajos y Avisa conviven como consumidores.** La fuente de verdad y la revisión humana
  están en la app que consume el servicio.

## Decisiones abiertas

Se resuelven en la fase indicada, con `TODO(human)` en el código cuando corresponda.

| Decisión | Fase |
|---|---|
| Forma del checklist (ítems por participante, rol y etapa). Reemplaza la "forma de los requisitos" del ADR 0001 | 5 |
| "Foto en el lugar equivocado": ¿entra en el enum `Inconsistencia` (afecta el sorteo y el set forzado de los modos existentes) o en uno propio? | 5 |
| Umbrales de calidad y ancho de la zona de duda | 6 |
| Verificación del lugar: ¿llamada aparte o en la misma que la extracción? | 7 |
| Cómo llegan los documentos a la API: bytes en el pedido o URL firmada de Supabase Storage | 9 |
| Cómo llega la Edge Function al servicio desplegado (token y lista de orígenes, túnel o red privada) | 13 |

Las decisiones abiertas del ADR 0001, con la numeración nueva:

| Decisión | Fase |
|---|---|
| Qué se verifica de la evidencia en una foto | 4: resuelta en el paso 4 (la página existe y el valor está en su cita; si no, el dato queda "no verificable") |
| Agregar un valor a un enum del export: ¿cambio menor o mayor? | 8 |
| La evidencia en el export: no, o solo la referencia al documento | 8 |
| Cómo devuelve fotos `generate_synthetic_legajo` | 11 |
| Métrica de agrupación | S1 |
