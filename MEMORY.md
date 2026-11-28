# MEMORY.md — RAG jurídico
Memoria del proyecto entre sesiones. Máximo ~50 líneas: resume o elimina lo que ya no aporte.

## Estado actual
- Spec 001 completada y validada; `model_probe.py` y sus 13 pruebas intactos.
- SDD 002 completada y validada: `app/rag/{config,loader,embeddings,vectorstore,graph,cli}.py` con CLI `build`/`ask`; T1–T8 marcadas; `specs/002-rag-core/spec.md` aprobada.
- `python3 -m unittest discover -s tests` → `Ran 41 tests`, `OK`, sin skipped; sin red ni credenciales reales.
- Revisión SIMULADA de `run_rag` verificó `RESPUESTA:`, `FUENTES:`, archivo/página y la advertencia de supervisión humana; no fue respuesta jurídica real ni hubo llamada a Gemini.
- Dependencias declaradas en `requirements.txt`, pero NO instaladas; siguen sin existir FastAPI, `app/main.py`, UI, CI ni ejecución real con credenciales.

## Decisiones (y por qué)
- SDD con aprobación explícita y una tarea por llamada: controla el alcance y evita cambios fuera de la tarea.
- `docs/constitution.md` con seis principios verificables: constitución aprobada antes de implementar.
- Alias `google|gemini` y `meta|llama` tras `strip()`: admite proveedor sin aceptar variantes ambiguas.
- Presencia de `GEMINI_API_KEY`/`LLAMA_API_KEY` sin validación de red: fallar temprano sin exponer credenciales; `.env` se carga con `override=False`, por lo que las variables exportadas prevalecen.
- CLI en lugar de servidor en esta spec: `build` indexa y `ask` responde; la pregunta por defecto es la del alcohol.
- Corpus mixto: solo 15 PDF de `Leyes oficiales/`; el `.md` se excluye y los PDF no penales se indexan sin presentarlos como especialidad penal.
- Embeddings Gemini fijos; LLM Google/Meta por entorno: cambiar el LLM no refactoriza FAISS ni LangGraph.
- Validación incremental con parche en memoria del `setUp` global de T1, sin modificarlo: permite verificar tareas antes del cierre sin romper pruebas existentes.
- `build_index` materializa el iterable una sola vez: evita agotar generadores y duplicar metadatos.
- 0 fragmentos = error de build: evita publicar un índice vacío como si fuera válido.
- Mensajes fijos sin excepciones: RF-11 impide fugar secretos en stdout/stderr.
- `config.py` carga `.env` al importarse (dotenv o lector de reserva): sin eso el CLI veía cero variables aunque `.env` existiera.

## Errores a evitar
- No usar `node --test`: la suite exacta es `python3 -m unittest discover -s tests`.
- No tocar `model_probe.py` ni su suite; no marcar casillas sin revisión del coordinador.
- No fingir ejecución real sin SDKs ni credenciales; las salidas simuladas se etiquetan como SIMULADAS.
- No presentar PDF no penales como evidencia de especialidad penal.
- No guardar ni imprimir secretos: solo nombres de variables en errores.
- No asumir que Python lee `.env` automáticamente: `config.py` ya lo carga sin sobrescribir lo exportado.

## Próximos pasos
- Instalar dependencias y configurar `.env` para ejecución real de `build`/`ask` (fuera de esta tarea).
- FastAPI, UI y CI pertenecen a fases futuras, fuera de la spec 002.
