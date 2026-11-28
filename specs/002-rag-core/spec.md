# Especificación 002 — Núcleo RAG por CLI

**Estado:** aprobada

## Contexto

El repositorio ya cuenta con la prueba SDD 001 validada (`model_probe.py`, pruebas en `tests/`, plantilla de entorno y dependencias base), que confirma la selección de proveedor por entorno, la comprobación de presencia de claves sin validarlas por red y la ejecución de pruebas sin red ni credenciales reales. Siguen sin existir `app/`, FastAPI, FAISS, LangGraph, interfaz de usuario, integración continua ni el pipeline RAG descrito como planeado en el README.

El corpus base disponible en `Leyes oficiales/` contiene 15 documentos PDF y un informe en Markdown. Es un corpus mixto de documentos legales dominicanos: la mayoría se relaciona con materia penal, pero también incluye documentos no penales (por ejemplo, protección animal, salud y régimen electoral). La especialización declarada del sistema sigue siendo el derecho penal dominicano; por eso los documentos no penales pueden indexarse y citarse por haber sido aprobados como parte del corpus PDF, pero sus citas no deben presentarse como evidencia de especialización penal. El objetivo de este incremento es construir el núcleo RAG de forma incremental: alimentar un índice con los PDF oficiales, recuperar evidencia y responder una consulta jurídica concreta desde la línea de comandos, manteniendo el desacoplamiento del modelo de lenguaje y la supervisión humana exigidos por el proyecto.

Las decisiones aprobadas para este incremento fijan: alcance solo núcleo RAG por CLI; inclusión de todos los `*.pdf` de `Leyes oficiales/` y exclusión del informe Markdown por extensión; uso de PyPDFLoader, FAISS y LangGraph; embeddings siempre con Gemini mediante `GEMINI_API_KEY` y `GEMINI_EMBEDDING_MODEL`, incluso si el LLM de respuesta es Meta/Llama; índice FAISS persistente en disco y regenerable; respuesta final mediante flujo LangGraph con LLM real por entorno y dobles de prueba sin red; pregunta exacta de alcohol cuando `ask` no recibe argumento; verificación con `python3 -m unittest discover -s tests` usando PDF fixture pequeño, embeddings y LLM falsos; y uso de subagentes generales con roles restringidos porque los subagentes planner/implementer/reviewer dedicados no están disponibles, manteniendo las mismas aprobaciones SDD.

## Objetivo

Entregar un núcleo RAG verificable por línea de comandos que indexe los PDF oficiales de `Leyes oficiales/`, recupere fragmentos relevantes con citas de archivo y página, y genere una respuesta fundamentada a la pregunta aprobada sobre consumo de alcohol. El incremento debe permitir construir el sistema poco a poco, sin acoplar la recuperación ni la orquestación a un proveedor concreto de LLM y sin exponer secretos.

## Fuera de alcance

- Servicios HTTP con FastAPI, endpoints, servidor de aplicación o despliegue web.
- Interfaz de usuario HTML/CSS/JS, visor de PDF o integración con GitHub Pages.
- Carga de PDF por parte del usuario y cualquier flujo de ingestión fuera del corpus `Leyes oficiales/`.
- Volatilidad de sesión de usuario, limpieza de cargas temporales o manejo de estado conversacional persistente entre usuarios.
- Generación de diagramas con Mermaid.js o Markdown renderizado como decisión de producto.
- Métricas cuantitativas, dataset de evaluación formal o benchmarking, postergados a depuración.
- Notebook de contingencia Jupyter/Colab.
- Fine-tuning, entrenamiento o ajuste de modelos.
- Autenticación, base de datos de usuarios, historial persistente o almacenamiento de datos personales.

## Requisitos funcionales

**RF-01 — Descubrimiento determinista del corpus.**
Cuando se solicite construir o regenerar el índice, el sistema deberá descubrir únicamente archivos con extensión `.pdf` dentro de `Leyes oficiales/`, excluir cualquier archivo que no sea PDF (incluido `Informe_de_Investigacion_Leyes_Penales_de_Republica_Dominica.md`) y procesarlos en un orden determinista.

**RF-02 — Extracción por página con procedencia.**
Cuando se procese un PDF del corpus, el sistema deberá extraer su contenido usando PyPDFLoader y conservar, para cada página extraída, la procedencia del archivo fuente y el número de página.

**RF-03 — Fragmentación reproducible.**
Cuando se prepare el contenido extraído para indexación, el sistema deberá fragmentarlo de forma reproducible, de modo que la misma entrada produzca fragmentos equivalentes, y cada fragmento deberá conservar la procedencia del archivo fuente y la página de origen.

**RF-04 — Embeddings Gemini por entorno.**
Cuando se generen embeddings para indexación o consulta, el sistema deberá usar Gemini con `GEMINI_API_KEY` y `GEMINI_EMBEDDING_MODEL` obtenidos del entorno, incluso si el LLM seleccionado para responder es Meta/Llama. El sistema no deberá usar credenciales de Llama para embeddings ni exponer valores de credenciales en salidas, errores o registros.

**RF-05 — Índice FAISS persistente y regenerable.**
Cuando finalice la construcción del índice, el sistema deberá persistir el índice FAISS en disco. Cuando el usuario solicite regenerarlo, el sistema deberá reconstruirlo a partir del corpus PDF descubierto, reemplazando el índice persistido anterior de forma controlada.

**RF-06 — Flujo RAG orquestado con LangGraph.**
Cuando se ejecute una consulta, el sistema deberá orquestar con LangGraph un flujo que recupere fragmentos relevantes del índice FAISS, construya un contexto fundamentado con esos fragmentos, invoque el LLM configurado por entorno y produzca una respuesta.

**RF-07 — Desacoplamiento del LLM de respuesta.**
Cuando cambie el proveedor o modelo de LLM configurado por entorno, el sistema deberá seguir usando el mismo índice FAISS, la misma recuperación y la misma orquestación LangGraph sin requerir refactorización de esos componentes. La configuración de embeddings Gemini permanecerá independiente de la selección del LLM de respuesta.

**RF-08 — Interfaz de línea de comandos.**
Cuando el usuario invoque la interfaz de línea de comandos, el sistema deberá ofrecer un comando `build` para construir o regenerar el índice y un comando `ask` para realizar consultas. Si `ask` se ejecuta sin argumento de pregunta, el sistema deberá usar exactamente la pregunta: `¿Soy totalmente responsable de los síntomas por ingerir alcohol de forma consciente?`

**RF-09 — Respuesta fundamentada con citas y supervisión humana.**
Cuando la recuperación devuelva al menos un fragmento con texto no vacío, el sistema deberá generar una respuesta fundamentada que incluya citas identificables de archivo y página que respalden la información presentada y una advertencia visible de que la salida requiere revisión por supervisión humana antes de usarse. La relevancia jurídica de los fragmentos recuperados queda sujeta a supervisión humana, sin aplicar un umbral numérico inventado.

**RF-10 — Ausencia de evidencia.**
Si la recuperación no devuelve ningún fragmento con texto no vacío, el sistema deberá escribir en stdout exactamente `No hay evidencia suficiente en el corpus para responder. Esta respuesta requiere supervisión humana.` terminado por salto de línea, no incluir citas, no inventar contenido jurídico y terminar con código de salida 0, sin exponer secretos.

**RF-11 — Manejo de errores sin secretos.**
Si falta una variable de entorno requerida, el corpus no contiene PDF válidos, el índice no existe para `ask`, o ocurre un fallo durante carga, embedding, persistencia, recuperación o generación, el sistema deberá terminar con error claro, código de salida distinto de 0 y mensajes que no expongan valores de credenciales ni secretos.

**RF-12 — Verificación automatizada sin red.**
Cuando se ejecute la suite de pruebas con `python3 -m unittest discover -s tests`, el sistema deberá permitir verificar el comportamiento con PDF fixture pequeño, embeddings falsos y LLM falso, sin acceso a red ni credenciales reales.

## Casos límite

- **Corpus mixto por extensión:** la carpeta `Leyes oficiales/` contiene un `.md`; el sistema lo ignora y solo indexa los 15 PDF.
- **Corpus mixto por dominio:** el corpus incluye PDF no penales aprobados para indexación; esos PDF pueden ser recuperados y citados con archivo y página, pero la respuesta no debe presentarlos como evidencia de especialización penal y debe mantener la advertencia de especialización/supervisión humana.
- **Versiones legales coexistentes:** el corpus incluye Código Penal 1884, Reglamento 2025 y 2026; la respuesta debe citar archivo y página para que el usuario distinga la fuente, sin ocultar que coexisten versiones.
- **Regeneración:** ejecutar `build` repetidamente no duplica evidencia de forma no controlada; el índice persistido resultante refleja el corpus descubierto en esa ejecución.
- **Consulta antes de construir:** `ask` sin índice persistido disponible falla con error claro y sin secretos, indicando la necesidad de construir el índice.
- **Variables de embedding ausentes:** si falta `GEMINI_API_KEY` o `GEMINI_EMBEDDING_MODEL`, la construcción o consulta que requiera embeddings falla antes de usar una credencial vacía o placeholder.
- **LLM de respuesta distinto:** si el LLM configurado es Meta/Llama, los embeddings siguen saliendo de Gemini; la ausencia de credenciales de Llama no bloquea la construcción del índice.
- **Evidencia insuficiente:** si la recuperación no devuelve ningún fragmento con texto no vacío, la salida es exactamente `No hay evidencia suficiente en el corpus para responder. Esta respuesta requiere supervisión humana.` en stdout, con código 0, sin citas y sin fabricar artículos, penas o fechas.
- **Secretos en errores:** excepciones de SDK, archivos faltantes o fallos de lectura no incluyen valores de `GEMINI_API_KEY`, `GEMINI_EMBEDDING_MODEL` ni credenciales del LLM.

## Criterios de aceptación

1. Existe una interfaz de línea de comandos con `build` y `ask`; `ask` sin argumento usa exactamente `¿Soy totalmente responsable de los síntomas por ingerir alcohol de forma consciente?`
2. `build` procesa solo archivos `.pdf` de `Leyes oficiales/` en orden determinista, excluye el `.md`, extrae por página con procedencia y genera un índice FAISS persistido en disco.
3. La regeneración del índice mediante `build` deja un índice utilizable que refleja el corpus actual, sin requerir borrado manual oculto fuera del comportamiento documentado.
4. Una consulta `ask` ejecuta el flujo LangGraph recuperación → contexto fundamentado → LLM → respuesta, y la respuesta contiene citas de archivo y página.
5. Cuando hay al menos un fragmento recuperado con texto no vacío, la respuesta generada incluye una advertencia visible de supervisión humana y citas identificables de archivo y página.
6. Si la recuperación no devuelve ningún fragmento con texto no vacío, stdout es exactamente `No hay evidencia suficiente en el corpus para responder. Esta respuesta requiere supervisión humana.`, la ejecución termina con código 0, no hay citas y no se inventa contenido jurídico.
7. Con LLM de respuesta configurado como Meta/Llama, el índice y la consulta usan embeddings Gemini por entorno; cambiar el LLM de respuesta no requiere refactorizar FAISS ni LangGraph.
8. Ninguna salida normal, error o registro expone valores de `GEMINI_API_KEY`, `GEMINI_EMBEDDING_MODEL` ni credenciales del LLM.
9. La suite `python3 -m unittest discover -s tests` pasa sin acceso a red ni credenciales reales, usando PDF fixture pequeño, embeddings falsos y LLM falso, y cubre RF-01 a RF-12.
10. Las fallas por configuración ausente, índice inexistente, corpus inválido o error de procesamiento terminan con código distinto de 0 y mensaje claro sin secretos.
