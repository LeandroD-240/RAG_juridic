# Plan de implementación — 002 Núcleo RAG por CLI

**Basado en:** `specs/002-rag-core/spec.md` (aprobada explícitamente por el usuario).

## Estado previo (YA HECHOS, no tareas)

- Spec 001 completada y validada (`specs/001-model-probe/`).
- `docs/constitution.md` creada y aprobada con los seis principios.
- `.opencode/agents/*.md` ajustados al comando exacto `python3 -m unittest discover -s tests`.
- Existen `model_probe.py`, `tests/test_model_probe.py` (13 pruebas), `requirements.txt` base y `.env.example` base. **No se modifican `model_probe.py` ni su suite.**

## Archivos reales a crear o modificar

| Ruta | Acción | Alcance |
| :--- | :--- | :--- |
| `app/__init__.py` | Crear | Paquete raíz de aplicación. |
| `app/rag/__init__.py` | Crear | Paquete del núcleo RAG. |
| `app/rag/config.py` | Crear | Lectura de entorno para corpus, índice, embeddings Gemini, LLM de respuesta y parámetros RAG; validaciones sin exponer secretos. |
| `app/rag/loader.py` | Crear | Descubrimiento determinista de PDF, extracción por página con PyPDFLoader y fragmentación reproducible con procedencia. |
| `app/rag/embeddings.py` | Crear | Embeddings Gemini por entorno (`GEMINI_API_KEY`, `GEMINI_EMBEDDING_MODEL`), independientes del LLM de respuesta. |
| `app/rag/vectorstore.py` | Crear | Construcción, persistencia, carga y regeneración del índice FAISS. |
| `app/rag/graph.py` | Crear | Flujo LangGraph: recuperación → contexto fundamentado → LLM → respuesta/citas o salida de ausencia de evidencia. |
| `app/rag/cli.py` | Crear | CLI con comandos `build` y `ask`; `ask` sin argumento usa la pregunta exacta aprobada. |
| `tests/test_rag_core.py` | Crear | Cobertura RF-01 a RF-12 con dobles, sin red ni credenciales reales. |
| `tests/fixtures/` | Crear | PDF fixture pequeño y corpus de prueba controlado. |
| `requirements.txt` | Modificar | Añadir `pypdf`, `langchain`, `langchain-community`, `langchain-google-genai`, `langchain-openai`, `langgraph`, `faiss-cpu`, sin fijar versiones salvo necesidad justificada. |
| `.env.example` | Modificar | Añadir `GEMINI_EMBEDDING_MODEL` y parámetros opcionales `RAG_CORPUS_DIR`, `RAG_INDEX_DIR`, `RAG_CHUNK_SIZE`, `RAG_CHUNK_OVERLAP`, `RAG_TOP_K`; sin valores reales de credenciales. |
| `.gitignore` | Crear/Modificar | Excluir `.env`, `__pycache__/`, `vectorstore/` y artefactos temporales equivalentes. |
| `AGENTS.md` | Modificar solo al cierre | Reflejar estado real tras completar SDD 002. |
| `MEMORY.md` | Modificar solo al cierre | Estado, decisiones y errores a evitar; sin secretos ni datos personales. |

## Decisiones técnicas (con alternativa descartada)

| Decisión | Alternativa descartada | Por qué |
| :--- | :--- | :--- |
| Embeddings siempre Gemini por entorno (`GEMINI_API_KEY`, `GEMINI_EMBEDDING_MODEL`). | Usar el mismo proveedor que el LLM de respuesta. | La spec lo fija: los embeddings no dependen del LLM de respuesta y no deben acoplar FAISS a Meta/Llama. |
| PyPDFLoader para extracción por página. | Otra librería de extracción. | Decisión aprobada por el usuario; conserva procedencia por página. |
| FAISS local persistente en disco, regenerable por `build`. | Índice solo en memoria. | Se requiere persistencia entre ejecuciones y regeneración controlada. |
| LangGraph para orquestar recuperación → contexto → LLM. | Cadena lineal simple. | Decisión aprobada y alineada con la arquitectura objetivo del proyecto. |
| CLI con `build` y `ask` en este incremento. | Exponer FastAPI ahora. | El alcance aprobado es núcleo RAG por CLI; FastAPI queda fuera. |
| Tests con dobles y PDF fixture pequeño. | Usar corpus real de 19 MB y llamadas de red. | Determinismo, velocidad, sin red, sin credenciales reales y sin depender de cuota. |
| Inyección de rutas de corpus/índice y fábricas de clientes en pruebas. | Rutas fijas y clientes reales. | Permite aislar FS y verificar comportamiento sin tocar `Leyes oficiales/` ni secretos. |

**Patrón «funciones puras con hoy como parámetro»:** no aplica. Este incremento no depende del reloj ni de fechas; introducirlo sería inventar una decisión ajena a la spec.

## Estrategia de validación

- Comando exacto: `python3 -m unittest discover -s tests`.
- Suite sin red ni credenciales reales: PDF fixture pequeño en `tests/fixtures/`, embeddings falsos y LLM falso.
- Cobertura RF-01 a RF-12, incluyendo orden determinista, procedencia por página, fragmentación reproducible, independencia embeddings/LLM, persistencia/regeneración FAISS, flujo LangGraph, pregunta exacta por defecto, citas, advertencia de supervisión humana, ausencia de evidencia con texto literal y código 0, y errores sin secretos.
- Inyección de rutas temporales para corpus e índice en tests; no escribir dentro de `Leyes oficiales/`.
- Revisión manual de la salida y citas antes de dar por válida la prueba (supervisión humana, principio 4).
- El revisor valida RF por RF sin editar; ninguna casilla se marca antes de aprobación.

## Riesgos

- **SDKs no instalados:** `langchain`, `langgraph`, `faiss-cpu`, `pypdf` y conectores pueden faltar. Mitigación: declararlos en `requirements.txt` y usar dobles en tests.
- **Coste/cuota de Gemini:** ejecución real consume cuota. Mitigación: tests sin red; ejecución real solo manual y fuera de CI.
- **PDF escaneados o con poco texto:** PyPDFLoader puede devolver texto vacío o pobre. Mitigación: caso límite de ausencia de evidencia y errores claros cuando el corpus no produce contenido útil.
- **Corpus mixto/versiones coexistentes:** PDF no penales y versiones antiguas pueden recuperarse. Mitigación: citar archivo/página, no presentar no penales como especialidad penal y mantener advertencia de supervisión.
- **Secretos en errores:** excepciones de SDK podrían filtrar credenciales. Mitigación: mensajes controlados, sin valores de entorno ni trazas con secretos.

## Mapa RF → parte del plan

| RF | Cobertura en el plan |
| :--- | :--- |
| RF-01 | `app/rag/loader.py`, T1/T2: descubrimiento solo PDF, exclusión de `.md`, orden determinista. |
| RF-02 | `app/rag/loader.py`, T1/T2: PyPDFLoader por página con `source` y `page`. |
| RF-03 | `app/rag/loader.py`, T1/T2: fragmentación reproducible conservando procedencia. |
| RF-04 | `app/rag/embeddings.py`, T1/T3: Gemini embeddings por entorno, sin credenciales en salidas. |
| RF-05 | `app/rag/vectorstore.py`, T1/T3: FAISS persistente y regenerable. |
| RF-06 | `app/rag/graph.py`, T1/T4: LangGraph recuperación → contexto → LLM → respuesta. |
| RF-07 | `app/rag/embeddings.py`, `graph.py`, T1/T4: LLM de respuesta desacoplado, embeddings Gemini fijos. |
| RF-08 | `app/rag/cli.py`, T1/T5: comandos `build`/`ask` y pregunta exacta por defecto. |
| RF-09 | `app/rag/graph.py`, `cli.py`, T1/T4/T5: citas archivo/página y advertencia de supervisión humana cuando hay evidencia. |
| RF-10 | `app/rag/graph.py`, `cli.py`, T1/T6: sin fragmentos con texto no vacío → stdout literal exacto, sin citas, código 0. |
| RF-11 | `app/rag/config.py`, `cli.py`, T1/T6: errores claros, código distinto de 0, sin secretos. |
| RF-12 | `tests/test_rag_core.py`, `tests/fixtures/`, T1-T8: `python3 -m unittest discover -s tests`, sin red ni credenciales reales. |
