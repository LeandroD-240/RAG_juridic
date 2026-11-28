"""Suite en rojo de la especificación 002 — núcleo RAG por CLI.

T1 crea estas pruebas antes de que exista ``app.rag``. Todos los clientes y
backend son dobles: no hay red ni credenciales reales. Las importaciones de
terceros se simulan en ``sys.modules`` dentro de las pruebas que lo requieren.
"""

import importlib
import io
import os
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

RAIZ = Path(__file__).resolve().parent.parent
FIXTURAS = Path(__file__).resolve().parent / "fixtures"


def _importar(nombre):
    try:
        return importlib.import_module(nombre)
    except ImportError:  # Estado T1: todavía no hay código de producción.
        return None


config = _importar("app.rag.config")
loader = _importar("app.rag.loader")
embeddings = _importar("app.rag.embeddings")
vectorstore = _importar("app.rag.vectorstore")
graph = _importar("app.rag.graph")
cli = _importar("app.rag.cli")

MODULOS_RAG = (
    ("app.rag.config", config),
    ("app.rag.loader", loader),
    ("app.rag.embeddings", embeddings),
    ("app.rag.vectorstore", vectorstore),
    ("app.rag.graph", graph),
    ("app.rag.cli", cli),
)

PREGUNTA_ALCOHOL = "¿Soy totalmente responsable de los síntomas por ingerir alcohol de forma consciente?"
SIN_EVIDENCIA = (
    "No hay evidencia suficiente en el corpus para responder. "
    "Esta respuesta requiere supervisión humana.\n"
)
ADVERTENCIA = "ADVERTENCIA: Esta respuesta requiere revisión por supervisión humana."
RESPUESTA_LLM = "La responsabilidad debe revisarse con el texto vigente."
SALIDA_RAG = f"RESPUESTA:\n{RESPUESTA_LLM}\n\nFUENTES:\n- Ley.pdf (página 4)\n\n{ADVERTENCIA}\n"

# Solo datos ficticios: nunca se imprimen ni se guardan.
CLAVE_GEMINI_PRUEBA = "SECRETO_GEMINI_RAG_PRUEBA"
MODELO_EMBEDDING_PRUEBA = "modelo-embedding-de-prueba"
CLAVE_LLM_PRUEBA = "SECRETO_LLM_RAG_PRUEBA"
MODELO_LLM_META_PRUEBA = "modelo-llama-de-prueba"
BASE_URL_META_PRUEBA = "https://llama.example.invalid/v1"
MODELO_LLM_GOOGLE_PRUEBA = "modelo-gemini-de-prueba"
VALORES_SENSIBLES = (
    CLAVE_GEMINI_PRUEBA,
    MODELO_EMBEDDING_PRUEBA,
    CLAVE_LLM_PRUEBA,
    MODELO_LLM_META_PRUEBA,
)

DEPENDENCIAS_RAG = (
    "pypdf",
    "langchain",
    "langchain-community",
    "langchain-google-genai",
    "langchain-openai",
    "langgraph",
    "faiss-cpu",
)
NOMBRES_ENV_RAG = (
    "GEMINI_EMBEDDING_MODEL",
    "RAG_CORPUS_DIR",
    "RAG_INDEX_DIR",
    "RAG_CHUNK_SIZE",
    "RAG_CHUNK_OVERLAP",
    "RAG_TOP_K",
)
ENTRADAS_GITIGNORE = (".env", "__pycache__/", "vectorstore/")


class RegistroSdk:
    """Registro en memoria de las llamadas a los SDK simulados."""

    def __init__(self):
        self.eventos = []

    def registrar(self, **datos):
        self.eventos.append(datos)


class SdkGeminiFalso:
    """Doble de los puntos de entrada de Gemini usados por embeddings."""

    registro = None

    def __init__(self, *args, **kwargs):
        self.__class__.registro.registrar(tipo="init", args=args, kwargs=kwargs)

    def embed_documents(self, texts):
        self.registro.registrar(tipo="documentos", textos=list(texts))
        return [[0.1, 0.2] for _ in texts]

    def embed_query(self, text):
        self.registro.registrar(tipo="consulta", texto=text)
        return [0.3, 0.4]

    def embed_content(self, **kwargs):
        self.registro.registrar(tipo="embed_content", kwargs=kwargs)
        return {"embedding": [0.1, 0.2]}

    @property
    def models(self):
        return self


class LlmSdkFalso:
    """Doble del cliente OpenAI compatible para Meta/Llama."""

    registro = None

    def __init__(self, *args, **kwargs):
        self.registro.registrar(tipo="openai_init", kwargs=kwargs)

    @property
    def chat(self):
        return self

    @property
    def completions(self):
        return self

    def create(self, **kwargs):
        self.registro.registrar(tipo="chat", kwargs=kwargs)
        mensaje = types.SimpleNamespace(content=RESPUESTA_LLM)
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=mensaje)])


def _modulos_sdk_falsos(registro):
    """Módulos falsos para que cualquier importación perezosa sea inofensiva."""
    SdkGeminiFalso.registro = registro
    LlmSdkFalso.registro = registro

    modulo_langchain = types.ModuleType("langchain_google_genai")
    modulo_langchain.GoogleGenerativeAIEmbeddings = SdkGeminiFalso

    modulo_genai = types.ModuleType("google.genai")
    modulo_genai.Client = SdkGeminiFalso

    modulo_generativeai = types.ModuleType("google.generativeai")
    modulo_generativeai.configure = lambda **kwargs: registro.registrar(
        tipo="configure", kwargs=kwargs
    )
    modulo_generativeai.embed_content = lambda **kwargs: (
        registro.registrar(tipo="embed_content", kwargs=kwargs) or {"embedding": [0.1, 0.2]}
    )

    modulo_google = types.ModuleType("google")
    modulo_google.genai = modulo_genai
    modulo_google.generativeai = modulo_generativeai

    modulo_openai = types.ModuleType("openai")
    modulo_openai.OpenAI = LlmSdkFalso

    return {
        "langchain_google_genai": modulo_langchain,
        "google": modulo_google,
        "google.genai": modulo_genai,
        "google.generativeai": modulo_generativeai,
        "openai": modulo_openai,
    }


class DocumentoFalso:
    """Documento con la forma que devuelve PyPDFLoader."""

    def __init__(self, texto, source, page):
        self.page_content = texto
        self.metadata = {"source": str(source), "page": page}


class CargadorFalso:
    def __init__(self, documentos):
        self.documentos = documentos

    def load(self):
        return list(self.documentos)


class EmbedderFalso:
    def __init__(self):
        self.documentos = []
        self.consultas = []

    def embed_documents(self, texts):
        self.documentos.append(list(texts))
        return [[float(len(texto))] for texto in texts]

    def embed_query(self, text):
        self.consultas.append(text)
        return [float(len(text))]


class BackendFalso:
    """Backend FAISS simulado con persistencia y búsqueda observables."""

    instancias = []
    resultados_globales = []

    def __init__(self, *args, **kwargs):
        self.argumentos = (args, kwargs)
        self.guardados = []
        self.cargados = []
        self.busquedas = []
        self.__class__.instancias.append(self)

    def save_local(self, ruta):
        self.guardados.append(str(ruta))

    def load_local(self, ruta, embedder=None):
        self.cargados.append(str(ruta))
        return self

    def similarity_search_with_score(self, query, k=None, *args, **kwargs):
        if k is None and args:
            k = args[0]
        self.busquedas.append((query, k))
        return list(self.__class__.resultados_globales)


class RetrieverFalso:
    def __init__(self, resultados):
        self.resultados = resultados
        self.llamadas = []

    def search(self, query, k):
        self.llamadas.append((query, k))
        return list(self.resultados)


class LlmFalso:
    def __init__(self, respuesta=RESPUESTA_LLM):
        self.respuesta = respuesta
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        return self.respuesta


class GrafoFalso:
    """Grafo observable que sustituye a LangGraph en los tests."""

    def __init__(self, *args, **kwargs):
        self.nodos = []
        self.aristas = []

    def add_node(self, nombre, *args, **kwargs):
        self.nodos.append(nombre)

    def add_edge(self, origen, destino, *args, **kwargs):
        self.aristas.append((origen, destino))

    def set_entry_point(self, nombre, *args, **kwargs):
        self.nodos.append(f"entrada:{nombre}")

    def compile(self, *args, **kwargs):
        return self


class IndiceFalso:
    """Se comporta como conteo, texto e índice con longitud."""

    def __init__(self, cantidad):
        self.cantidad = cantidad

    def __len__(self):
        return self.cantidad

    def __int__(self):
        return self.cantidad

    def __str__(self):
        return str(self.cantidad)


class PruebaRag(unittest.TestCase):
    """Utilidades compartidas por todas las pruebas de la spec 002."""

    def setUp(self):
        for nombre, modulo in MODULOS_RAG:
            if modulo is None:
                self.fail(f"T1: aún no existe {nombre}; la suite debe estar en rojo")

    def settings(self, **cambios):
        valores = {
            "corpus_dir": FIXTURAS,
            "index_dir": FIXTURAS / "indice",
            "gemini_api_key": CLAVE_GEMINI_PRUEBA,
            "embedding_model": MODELO_EMBEDDING_PRUEBA,
            "llm_provider": "google",
            "llm_model": MODELO_LLM_GOOGLE_PRUEBA,
            "llama_base_url": None,
            "chunk_size": 64,
            "chunk_overlap": 8,
            "top_k": 3,
        }
        valores.update(cambios)
        return config.Settings(**valores)

    def assertSinSecretos(self, salida, error, valores=VALORES_SENSIBLES):
        texto = salida + error
        self.assertTrue(all(valor not in texto for valor in valores), "Apareció un valor sensible")

    @staticmethod
    def fabrica_settings(ajustes):
        def construir(*args, **kwargs):
            return ajustes

        construir.from_env = staticmethod(lambda env=None: ajustes)
        return construir


class TestConfiguracion(PruebaRag):
    """RF-04, RF-11: entorno, defaults y confidencialidad."""

    def test_settings_from_env_valores_y_argumento(self):
        entorno = {
            "RAG_CORPUS_DIR": str(FIXTURAS),
            "RAG_INDEX_DIR": str(FIXTURAS / "indice"),
            "GEMINI_API_KEY": CLAVE_GEMINI_PRUEBA,
            "GEMINI_EMBEDDING_MODEL": MODELO_EMBEDDING_PRUEBA,
            "MODEL_PROVIDER": "meta",
            "LLAMA_MODEL": MODELO_LLM_META_PRUEBA,
            "GEMINI_MODEL": MODELO_LLM_GOOGLE_PRUEBA,
            "LLAMA_BASE_URL": BASE_URL_META_PRUEBA,
            "RAG_CHUNK_SIZE": "256",
            "RAG_CHUNK_OVERLAP": "32",
            "RAG_TOP_K": "5",
        }
        with patch.dict(os.environ, entorno, clear=True):
            ajustes = config.Settings.from_env()
        self.assertEqual(Path(ajustes.corpus_dir), FIXTURAS)
        self.assertEqual(Path(ajustes.index_dir), FIXTURAS / "indice")
        self.assertEqual(ajustes.gemini_api_key, CLAVE_GEMINI_PRUEBA)
        self.assertEqual(ajustes.embedding_model, MODELO_EMBEDDING_PRUEBA)
        self.assertEqual(ajustes.llm_provider, "meta")
        self.assertEqual(ajustes.llm_model, MODELO_LLM_META_PRUEBA)
        self.assertEqual(ajustes.llama_base_url, BASE_URL_META_PRUEBA)
        self.assertEqual(ajustes.chunk_size, 256)
        self.assertEqual(ajustes.chunk_overlap, 32)
        self.assertEqual(ajustes.top_k, 5)

        with patch.dict(os.environ, {}, clear=True):
            desde_argumento = config.Settings.from_env(entorno)
        self.assertEqual(desde_argumento.embedding_model, MODELO_EMBEDDING_PRUEBA)
        self.assertEqual(desde_argumento.llm_provider, "meta")

    def test_settings_llm_google_usa_gemini_model(self):
        entorno = {
            "GEMINI_API_KEY": CLAVE_GEMINI_PRUEBA,
            "GEMINI_EMBEDDING_MODEL": MODELO_EMBEDDING_PRUEBA,
            "MODEL_PROVIDER": "google",
            "GEMINI_MODEL": MODELO_LLM_GOOGLE_PRUEBA,
        }
        with patch.dict(os.environ, entorno, clear=True):
            ajustes = config.Settings.from_env()
        self.assertEqual(ajustes.llm_provider, "google")
        self.assertEqual(ajustes.llm_model, MODELO_LLM_GOOGLE_PRUEBA)

    def test_settings_defaults_y_repr_sin_secretos(self):
        minimo = {
            "GEMINI_API_KEY": CLAVE_GEMINI_PRUEBA,
            "GEMINI_EMBEDDING_MODEL": MODELO_EMBEDDING_PRUEBA,
            "MODEL_PROVIDER": "meta",
            "LLAMA_MODEL": MODELO_LLM_META_PRUEBA,
            "LLAMA_BASE_URL": BASE_URL_META_PRUEBA,
        }
        with patch.dict(os.environ, minimo, clear=True):
            ajustes = config.Settings.from_env()
        self.assertIsInstance(ajustes.chunk_size, int)
        self.assertGreater(ajustes.chunk_size, 0)
        self.assertIsInstance(ajustes.chunk_overlap, int)
        self.assertGreaterEqual(ajustes.chunk_overlap, 0)
        self.assertLess(ajustes.chunk_overlap, ajustes.chunk_size)
        self.assertIsInstance(ajustes.top_k, int)
        self.assertGreater(ajustes.top_k, 0)
        texto = repr(ajustes) + str(ajustes)
        self.assertTrue(CLAVE_GEMINI_PRUEBA not in texto, "repr/str expone la clave Gemini")

    def test_settings_gemini_ausente_falla(self):
        with patch.dict(os.environ, {"MODEL_PROVIDER": "google"}, clear=True):
            with self.assertRaises(Exception):
                config.Settings.from_env()


class TestCorpus(PruebaRag):
    """RF-01, RF-02, RF-03: descubrimiento, procedencia y fragmentación."""

    def test_discover_pdfs_solo_pdf_y_orden_determinista(self):
        with tempfile.TemporaryDirectory() as temporal:
            corpus = Path(temporal)
            (corpus / "zeta.pdf").write_text("%PDF-1.4\n", encoding="utf-8")
            (corpus / "mini.pdf").write_text("%PDF-1.4\n", encoding="utf-8")
            (corpus / "informe.md").write_text("# informe", encoding="utf-8")
            (corpus / "nota.txt").write_text("nota", encoding="utf-8")
            descubiertos = loader.discover_pdfs(corpus)
        self.assertEqual([ruta.name for ruta in descubiertos], ["mini.pdf", "zeta.pdf"])

    def test_load_pages_conserva_procedencia_y_pagina(self):
        rutas = []

        def fabrica(ruta):
            rutas.append(Path(ruta))
            return CargadorFalso(
                [
                    DocumentoFalso("Artículo uno sobre alcohol. ", "mini.pdf", 1),
                    DocumentoFalso("Artículo dos sobre responsabilidad. ", "mini.pdf", 2),
                ]
            )

        paginas = loader.load_pages(FIXTURAS, loader_factory=fabrica)
        self.assertEqual([ruta.name for ruta in rutas], ["mini.pdf"])
        self.assertEqual(len(paginas), 2)
        self.assertTrue(all(isinstance(pagina, loader.PageDoc) for pagina in paginas))
        self.assertEqual(paginas[0].text, "Artículo uno sobre alcohol. ")
        self.assertEqual(paginas[1].text, "Artículo dos sobre responsabilidad. ")
        self.assertTrue(str(paginas[0].source).endswith("mini.pdf"))
        self.assertEqual(paginas[0].page, 1)
        self.assertEqual(paginas[1].page, 2)

    def test_chunk_pages_reproducible_con_overlap(self):
        pagina = loader.PageDoc("ABCDEFGHIJKLMNO", "mini.pdf", 3)
        primeros = loader.chunk_pages([pagina], 6, 2)
        segundos = loader.chunk_pages([pagina], 6, 2)
        normalize = lambda grupos: [
            (fragmento.text, str(fragmento.source), fragmento.page) for fragmento in grupos
        ]
        self.assertEqual(normalize(primeros), normalize(segundos))
        self.assertGreaterEqual(len(primeros), 2)
        self.assertTrue(all(isinstance(c, loader.Chunk) for c in primeros))
        self.assertTrue(all(len(c.text) <= 6 for c in primeros))
        self.assertTrue(all(str(c.source) == "mini.pdf" and c.page == 3 for c in primeros))
        self.assertEqual(primeros[0].text[-2:], primeros[1].text[:2])

        dos_paginas = [
            loader.PageDoc("texto de la primera páginaaaaa", "a.pdf", 1),
            loader.PageDoc("texto de la segunda páginabbbb", "b.pdf", 7),
        ]
        fragmentos = loader.chunk_pages(dos_paginas, 6, 2)
        self.assertTrue(any(str(c.source) == "b.pdf" and c.page == 7 for c in fragmentos))


class TestEmbeddings(PruebaRag):
    """RF-04, RF-07: embeddings Gemini por entorno, sin secretos."""

    def test_embeddings_usan_clave_y_modelo_del_settings(self):
        registro = RegistroSdk()
        salida, error = io.StringIO(), io.StringIO()
        with patch.dict(sys.modules, _modulos_sdk_falsos(registro)), redirect_stdout(
            salida
        ), redirect_stderr(error):
            embedder = embeddings.GeminiEmbedder(self.settings())
            vectores = embedder.embed_documents(["uno", "dos"])
            vector = embedder.embed_query("consulta")
        eventos = repr(registro.eventos)
        self.assertTrue(CLAVE_GEMINI_PRUEBA in eventos, "No se usó la clave Gemini del settings")
        self.assertTrue(
            MODELO_EMBEDDING_PRUEBA in eventos, "No se usó el modelo de embeddings del settings"
        )
        self.assertEqual(len(vectores), 2)
        self.assertTrue(len(vector) > 0)
        self.assertEqual(salida.getvalue(), "")
        self.assertEqual(error.getvalue(), "")
        self.assertSinSecretos(salida.getvalue(), error.getvalue())

    def test_embeddings_no_dependen_del_llm_meta(self):
        registro = RegistroSdk()
        ajustes = self.settings(
            llm_provider="meta",
            llm_model=MODELO_LLM_META_PRUEBA,
            llama_base_url=BASE_URL_META_PRUEBA,
        )
        with patch.dict(sys.modules, _modulos_sdk_falsos(registro)), redirect_stdout(
            io.StringIO()
        ), redirect_stderr(io.StringIO()):
            embedder = embeddings.GeminiEmbedder(ajustes)
            embedder.embed_query("consulta")
        eventos = repr(registro.eventos)
        self.assertTrue(CLAVE_GEMINI_PRUEBA in eventos, "Los embeddings no usaron Gemini")
        self.assertTrue(MODELO_EMBEDDING_PRUEBA in eventos, "Falta el modelo de embeddings")
        self.assertTrue(BASE_URL_META_PRUEBA not in eventos, "Se mezcló la config de Meta")


class TestVectorstore(PruebaRag):
    """RF-05, RF-07: persistencia, carga, recuperación y regeneración."""

    def setUp(self):
        super().setUp()
        BackendFalso.instancias.clear()
        BackendFalso.resultados_globales = []

    def test_build_y_load_con_backend_falso(self):
        fragmentos = [
            loader.Chunk("fragmento uno", "mini.pdf", 1),
            loader.Chunk("fragmento dos", "mini.pdf", 2),
        ]
        embedder = EmbedderFalso()
        fabricas = []

        def fabrica(*args, **kwargs):
            backend = BackendFalso(*args, **kwargs)
            fabricas.append(backend)
            return backend

        vectorstore.build_index(fragmentos, embedder, FIXTURAS / "indice", backend_factory=fabrica)
        self.assertTrue(fabricas, "No se usó el backend inyectado")
        self.assertTrue(any(b.guardados for b in fabricas), "No se persistió el índice")
        self.assertTrue(embedder.documentos, "No se generaron embeddings de los fragmentos")

        cargado = vectorstore.load_index(
            FIXTURAS / "indice", embedder, backend_factory=fabrica
        )
        self.assertIsNotNone(cargado)
        self.assertTrue(any(b.cargados for b in fabricas), "No se cargó el índice persistido")

    def test_retrieve_respeta_top_k_y_procedencia(self):
        BackendFalso.resultados_globales = [
            (DocumentoFalso("texto uno", "Ley.pdf", 4), 0.9),
            (DocumentoFalso("texto dos", "Reglamento.pdf", 7), 0.8),
            (DocumentoFalso("texto tres", "Codigo.pdf", 1), 0.7),
        ]
        backend = BackendFalso()
        resultados = vectorstore.retrieve(backend, "pregunta", top_k=2)
        self.assertEqual(len(resultados), 2)
        self.assertTrue(all(isinstance(r, vectorstore.Retrieved) for r in resultados))
        self.assertEqual(resultados[0].text, "texto uno")
        self.assertEqual(str(resultados[0].source), "Ley.pdf")
        self.assertEqual(resultados[0].page, 4)
        self.assertAlmostEqual(resultados[0].score, 0.9, places=5)
        self.assertTrue(backend.busquedas)
        self.assertEqual(backend.busquedas[-1][1], 2)

    def test_regeneracion_no_duplica_fragmentos(self):
        fragmentos = [
            loader.Chunk("fragmento uno", "mini.pdf", 1),
            loader.Chunk("fragmento dos", "mini.pdf", 2),
        ]
        embedder = EmbedderFalso()
        destino = FIXTURAS / "indice"

        def fabrica(*args, **kwargs):
            return BackendFalso(*args, **kwargs)

        vectorstore.build_index(fragmentos, embedder, destino, backend_factory=fabrica)
        primera = len(embedder.documentos[-1])
        vectorstore.build_index(fragmentos, embedder, destino, backend_factory=fabrica)
        segunda = len(embedder.documentos[-1])
        self.assertEqual(primera, len(fragmentos))
        self.assertEqual(segunda, len(fragmentos))


class TestGrafo(PruebaRag):
    """RF-06, RF-07, RF-09, RF-10: flujo, citas y supervisión."""

    def _evidencia(self, *textos_fuente):
        return [
            vectorstore.Retrieved(texto, fuente, pagina, 0.9 - indice * 0.01)
            for indice, (texto, fuente, pagina) in enumerate(textos_fuente)
        ]

    def test_run_rag_con_evidencia_formato_y_prompt(self):
        evidencia = self._evidencia(
            ("El consumo consciente no exime responsabilidad. ", "Ley_Alcohol.pdf", 3),
            ("Código Penal 1884, artículo 12. ", "Codigo_Penal_1884.pdf", 12),
            ("Código Penal 1884, artículo 12. ", "Codigo_Penal_1884.pdf", 12),
        )
        recuperador = RetrieverFalso(evidencia)
        llm = LlmFalso()
        salida = graph.run_rag(PREGUNTA_ALCOHOL, recuperador, llm, self.settings())
        esperado = (
            f"RESPUESTA:\n{RESPUESTA_LLM}\n\nFUENTES:\n"
            "- Ley_Alcohol.pdf (página 3)\n"
            "- Codigo_Penal_1884.pdf (página 12)\n"
            f"\n{ADVERTENCIA}\n"
        )
        self.assertEqual(salida, esperado)
        self.assertEqual(len(llm.prompts), 1)
        prompt = llm.prompts[0]
        for fragmento in (
            PREGUNTA_ALCOHOL,
            "El consumo consciente no exime responsabilidad. ",
            "Código Penal 1884, artículo 12. ",
            "Ley_Alcohol.pdf",
            "Codigo_Penal_1884.pdf",
            "12",
        ):
            self.assertIn(fragmento, prompt)
        self.assertTrue(recuperador.llamadas)
        self.assertEqual(recuperador.llamadas[0][0], PREGUNTA_ALCOHOL)

    def test_run_rag_sin_evidencia_no_llama_al_llm(self):
        for evidencia in ([], self._evidencia(("", "vacio.pdf", 1))):
            with self.subTest(cantidad=len(evidencia)):
                llm = LlmFalso()
                salida = graph.run_rag(PREGUNTA_ALCOHOL, RetrieverFalso(evidencia), llm, self.settings())
                self.assertEqual(salida, SIN_EVIDENCIA)
                self.assertEqual(llm.prompts, [])
                self.assertNotIn("FUENTES:", salida)
                self.assertSinSecretos(salida, "")

    def test_citas_versiones_coexistentes(self):
        evidencia = self._evidencia(
            ("Texto del código de 1884. ", "Codigo_Penal_1884.pdf", 5),
            ("Texto del reglamento de 2026. ", "Reglamento_2026.pdf", 2),
        )
        salida = graph.run_rag(PREGUNTA_ALCOHOL, RetrieverFalso(evidencia), LlmFalso(), self.settings())
        self.assertIn("- Codigo_Penal_1884.pdf (página 5)", salida)
        self.assertIn("- Reglamento_2026.pdf (página 2)", salida)
        self.assertIn(ADVERTENCIA, salida)

    def test_build_graph_usa_graph_factory_inyectado(self):
        grafos = []

        def fabrica(*args, **kwargs):
            grafo = GrafoFalso(*args, **kwargs)
            grafos.append(grafo)
            return grafo

        recuperador = RetrieverFalso([])
        llm = LlmFalso()
        construido = graph.build_graph(
            recuperador, llm, self.settings(), graph_factory=fabrica
        )
        self.assertTrue(grafos, "No se usó el graph_factory inyectado")
        self.assertTrue(grafos[0].nodos, "El grafo inyectado no tiene nodos")
        self.assertIsNotNone(construido)


class TestCli(PruebaRag):
    """RF-05, RF-08 a RF-11: comandos build/ask y errores sin secretos."""

    def test_build_imprime_conteo(self):
        salida, error = io.StringIO(), io.StringIO()
        ajustes = self.settings()
        with (
            patch.object(cli, "Settings", self.fabrica_settings(ajustes), create=True),
            patch.object(cli, "build_index", lambda *a, **k: IndiceFalso(3), create=True),
            redirect_stdout(salida),
            redirect_stderr(error),
        ):
            codigo = cli.main(["build"])
        self.assertEqual(codigo, 0)
        self.assertEqual(salida.getvalue(), "Índice construido con 3 fragmentos.\n")
        self.assertEqual(error.getvalue(), "")

    def _ejecutar_ask(self, argumentos, ajustes):
        salida, error = io.StringIO(), io.StringIO()
        registro = RegistroSdk()
        llamadas_rag = []
        resultados = [
            vectorstore.Retrieved("Texto de evidencia. ", "Ley.pdf", 4, 0.9),
        ]

        def rag_falso(*args, **kwargs):
            llamadas_rag.append((args, kwargs))
            return SALIDA_RAG

        def recuperar_falso(*args, **kwargs):
            return list(resultados)

        with (
            patch.dict(sys.modules, _modulos_sdk_falsos(registro)),
            patch.object(cli, "Settings", self.fabrica_settings(ajustes), create=True),
            patch.object(cli, "load_index", lambda *a, **k: object(), create=True),
            patch.object(cli, "retrieve", recuperar_falso, create=True),
            patch.object(vectorstore, "retrieve", recuperar_falso, create=True),
            patch.object(cli, "run_rag", rag_falso, create=True),
            patch.object(graph, "run_rag", rag_falso, create=True),
            redirect_stdout(salida),
            redirect_stderr(error),
        ):
            codigo = cli.main(argumentos)
        return codigo, salida.getvalue(), error.getvalue(), llamadas_rag

    def test_ask_pregunta_por_defecto(self):
        with tempfile.TemporaryDirectory() as temporal:
            indice = Path(temporal)
            (indice / "index.faiss").write_bytes(b"")
            codigo, salida, error, llamadas = self._ejecutar_ask(
                ["ask"], self.settings(index_dir=indice)
            )
        self.assertEqual(codigo, 0)
        self.assertEqual(salida, SALIDA_RAG)
        self.assertEqual(error, "")
        self.assertTrue(llamadas)
        args, kwargs = llamadas[0]
        pregunta = args[0] if args else kwargs.get("question")
        self.assertEqual(pregunta, PREGUNTA_ALCOHOL)
        self.assertSinSecretos(salida, error)

    def test_ask_pregunta_explicita(self):
        pregunta = "¿Qué dice el reglamento de 2026?"
        with tempfile.TemporaryDirectory() as temporal:
            indice = Path(temporal)
            (indice / "index.faiss").write_bytes(b"")
            codigo, salida, error, llamadas = self._ejecutar_ask(
                ["ask", pregunta], self.settings(index_dir=indice)
            )
        self.assertEqual(codigo, 0)
        self.assertEqual(salida, SALIDA_RAG)
        self.assertEqual(error, "")
        args, kwargs = llamadas[0]
        self.assertEqual(args[0] if args else kwargs.get("question"), pregunta)

    def test_ask_sin_indice_error_exacto(self):
        salida, error = io.StringIO(), io.StringIO()

        def sin_indice(*args, **kwargs):
            raise FileNotFoundError("índice ausente")

        with tempfile.TemporaryDirectory() as temporal:
            ajustes = self.settings(index_dir=Path(temporal) / "no-existe")
            with (
                patch.object(cli, "Settings", self.fabrica_settings(ajustes), create=True),
                patch.object(cli, "load_index", sin_indice, create=True),
                redirect_stdout(salida),
                redirect_stderr(error),
            ):
                codigo = cli.main(["ask"])
        self.assertEqual(codigo, 1)
        self.assertEqual(error.getvalue(), "Índice no encontrado; ejecuta build primero.")
        self.assertEqual(salida.getvalue(), "")
        self.assertSinSecretos(salida.getvalue(), error.getvalue())

    def test_build_fallo_sin_secretos(self):
        salida, error = io.StringIO(), io.StringIO()

        def falla(*args, **kwargs):
            raise RuntimeError(f"fallo con {CLAVE_GEMINI_PRUEBA} y {MODELO_EMBEDDING_PRUEBA}")

        with (
            patch.object(cli, "Settings", self.fabrica_settings(self.settings()), create=True),
            patch.object(cli, "build_index", falla, create=True),
            redirect_stdout(salida),
            redirect_stderr(error),
        ):
            codigo = cli.main(["build"])
        self.assertNotEqual(codigo, 0)
        self.assertTrue(error.getvalue() != "", "Debe haber mensaje de error")
        self.assertSinSecretos(salida.getvalue(), error.getvalue())


class TestCargaEnv(PruebaRag):
    """Regresión: el CLI debe encontrar las variables del .env local."""

    def _escribir_env(self, directorio, **valores):
        ruta = Path(directorio) / ".env"
        lineas = [f"{clave}={valor}" for clave, valor in valores.items()]
        ruta.write_text("\n".join(lineas) + "\n", encoding="utf-8")
        return ruta

    def test_cargar_env_hace_utilizable_settings(self):
        with tempfile.TemporaryDirectory() as temporal:
            ruta = self._escribir_env(
                temporal,
                MODEL_PROVIDER="google",
                GEMINI_API_KEY=CLAVE_GEMINI_PRUEBA,
                GEMINI_EMBEDDING_MODEL=MODELO_EMBEDDING_PRUEBA,
                GEMINI_MODEL=MODELO_LLM_GOOGLE_PRUEBA,
                RAG_CORPUS_DIR=str(FIXTURAS),
            )
            with patch.dict(os.environ, {}, clear=True):
                config.cargar_env(ruta)
                ajustes = config.Settings.from_env()
        self.assertEqual(ajustes.gemini_api_key, CLAVE_GEMINI_PRUEBA)
        self.assertEqual(ajustes.embedding_model, MODELO_EMBEDDING_PRUEBA)
        self.assertEqual(ajustes.llm_model, MODELO_LLM_GOOGLE_PRUEBA)
        self.assertEqual(Path(ajustes.corpus_dir), FIXTURAS)

    def test_variables_exportadas_no_sobrescritas(self):
        with tempfile.TemporaryDirectory() as temporal:
            ruta = self._escribir_env(
                temporal,
                GEMINI_API_KEY=CLAVE_GEMINI_PRUEBA,
                RAG_TOP_K="9",
            )
            exportadas = {
                "GEMINI_API_KEY": "VALOR_EXPORTADO_PRUEBA",
                "RAG_TOP_K": "2",
            }
            with patch.dict(os.environ, exportadas, clear=True):
                config.cargar_env(ruta)
                self.assertEqual(os.environ["GEMINI_API_KEY"], exportadas["GEMINI_API_KEY"])
                self.assertEqual(os.environ["RAG_TOP_K"], exportadas["RAG_TOP_K"])


def _artefactos_t7_listos():
    """CA T7: solo se activa cuando dependencias, entorno y gitignore existen."""
    ruta_requisitos = RAIZ / "requirements.txt"
    ruta_entorno = RAIZ / ".env.example"
    ruta_gitignore = RAIZ / ".gitignore"
    if not (ruta_requisitos.is_file() and ruta_entorno.is_file() and ruta_gitignore.is_file()):
        return False
    requisitos = ruta_requisitos.read_text(encoding="utf-8")
    entorno = ruta_entorno.read_text(encoding="utf-8")
    gitignore = ruta_gitignore.read_text(encoding="utf-8")
    return (
        all(dependencia in requisitos for dependencia in DEPENDENCIAS_RAG)
        and all(nombre in entorno for nombre in NOMBRES_ENV_RAG)
        and all(entrada in gitignore for entrada in ENTRADAS_GITIGNORE)
    )


class TestArtefactos(PruebaRag):
    """CA T7: dependencias, plantilla y gitignore; se activa al cierre."""

    @unittest.skipUnless(_artefactos_t7_listos(), "T7: faltan dependencias, variables o .gitignore")
    def test_dependencias_entorno_y_gitignore(self):
        requisitos = (RAIZ / "requirements.txt").read_text(encoding="utf-8")
        entorno = (RAIZ / ".env.example").read_text(encoding="utf-8")
        gitignore = (RAIZ / ".gitignore").read_text(encoding="utf-8")
        self.assertTrue(
            all(dependencia in requisitos for dependencia in DEPENDENCIAS_RAG),
            "Faltan dependencias RAG en requirements.txt",
        )
        self.assertTrue(
            all(nombre in entorno for nombre in NOMBRES_ENV_RAG),
            "Faltan variables RAG en .env.example",
        )
        self.assertTrue(
            all(entrada in gitignore for entrada in ENTRADAS_GITIGNORE),
            "Faltan entradas en .gitignore",
        )
        self.assertTrue(
            all(valor not in entorno for valor in VALORES_SENSIBLES),
            "La plantilla contiene valores sensibles",
        )


class TestErroresT6(PruebaRag):
    """RF-11 y CA-10: iterable de un solo uso, corpus vacío y sin secretos."""

    def test_build_index_iterable_unico_conserva_metadatos(self):
        esperados = [
            loader.Chunk(f"texto {numero}", f"Ley_{numero}.pdf", numero)
            for numero in range(3)
        ]
        fragmentos = (fragmento for fragmento in esperados)
        embedder = EmbedderFalso()
        creados = []

        def fabrica(*args, **kwargs):
            backend = BackendFalso(*args, **kwargs)
            creados.append(backend)
            return backend

        vectorstore.build_index(
            fragmentos, embedder, FIXTURAS / "indice", backend_factory=fabrica
        )
        self.assertEqual(len(creados), 1)
        argumentos = creados[0].argumentos[0]
        self.assertEqual(len(argumentos[1]), len(esperados))
        self.assertEqual(len(argumentos[0]), len(esperados))
        self.assertEqual(
            [metadato["source"] for metadato in argumentos[1]],
            [str(fragmento.source) for fragmento in esperados],
        )
        self.assertEqual(
            [metadato["page"] for metadato in argumentos[1]],
            [fragmento.page for fragmento in esperados],
        )
        self.assertEqual(len(embedder.documentos), 1)
        self.assertEqual(
            embedder.documentos[0], [fragmento.text for fragmento in esperados]
        )

    def test_build_sin_fragmentos_falla(self):
        salida, error = io.StringIO(), io.StringIO()
        with (
            patch.object(cli, "Settings", self.fabrica_settings(self.settings()), create=True),
            patch.object(cli, "load_pages", lambda *a, **k: [], create=True),
            patch.object(cli, "build_index", lambda *a, **k: IndiceFalso(0), create=True),
            redirect_stdout(salida),
            redirect_stderr(error),
        ):
            codigo = cli.main(["build"])
        self.assertEqual(codigo, 1)
        self.assertEqual(error.getvalue(), "Error al construir el índice.")
        self.assertEqual(salida.getvalue(), "")
        self.assertSinSecretos(salida.getvalue(), error.getvalue())

    def test_ask_fallo_recuperacion_sin_secretos(self):
        salida, error = io.StringIO(), io.StringIO()

        def falla(*args, **kwargs):
            raise RuntimeError(f"fallo con {CLAVE_GEMINI_PRUEBA}")

        with tempfile.TemporaryDirectory() as temporal:
            indice = Path(temporal)
            (indice / "index.faiss").write_bytes(b"")
            with (
                patch.object(
                    cli,
                    "Settings",
                    self.fabrica_settings(self.settings(index_dir=indice)),
                    create=True,
                ),
                patch.object(cli, "load_index", lambda *a, **k: object(), create=True),
                patch.object(cli, "retrieve", falla, create=True),
                redirect_stdout(salida),
                redirect_stderr(error),
            ):
                codigo = cli.main(["ask"])
        self.assertEqual(codigo, 1)
        self.assertEqual(error.getvalue(), "Error al responder la pregunta.")
        self.assertEqual(salida.getvalue(), "")
        self.assertNotIn(CLAVE_GEMINI_PRUEBA, error.getvalue())
        self.assertNotIn("fallo con", error.getvalue())
        self.assertSinSecretos(salida.getvalue(), error.getvalue())

    def test_ask_fallo_generacion_sin_secretos(self):
        salida, error = io.StringIO(), io.StringIO()

        def falla(*args, **kwargs):
            raise RuntimeError(f"fallo con {CLAVE_LLM_PRUEBA}")

        with tempfile.TemporaryDirectory() as temporal:
            indice = Path(temporal)
            (indice / "index.faiss").write_bytes(b"")
            with (
                patch.object(
                    cli,
                    "Settings",
                    self.fabrica_settings(self.settings(index_dir=indice)),
                    create=True,
                ),
                patch.object(cli, "load_index", lambda *a, **k: object(), create=True),
                patch.object(
                    cli,
                    "retrieve",
                    lambda *a, **k: [
                        vectorstore.Retrieved("Texto de evidencia. ", "Ley.pdf", 4, 0.9)
                    ],
                    create=True,
                ),
                patch.object(cli, "run_rag", falla, create=True),
                redirect_stdout(salida),
                redirect_stderr(error),
            ):
                codigo = cli.main(["ask"])
        self.assertEqual(codigo, 1)
        self.assertEqual(error.getvalue(), "Error al responder la pregunta.")
        self.assertEqual(salida.getvalue(), "")
        self.assertNotIn(CLAVE_LLM_PRUEBA, error.getvalue())
        self.assertNotIn("fallo con", error.getvalue())
        self.assertSinSecretos(salida.getvalue(), error.getvalue())


if __name__ == "__main__":
    unittest.main()
