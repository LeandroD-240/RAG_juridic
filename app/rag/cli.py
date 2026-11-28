"""Interfaz de línea de comandos del núcleo RAG: ``build`` y ``ask``.

Todas las librerías de terceros se importan dentro de objetos diferidos: con
``build_index`` o ``run_rag`` sustituidos por dobles no se carga ningún SDK.
Los mensajes de error son fijos y nunca incluyen excepciones ni credenciales.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .config import Settings
from .embeddings import GeminiEmbedder
from .graph import run_rag
from .loader import chunk_pages, load_pages
from .vectorstore import build_index, load_index, retrieve

PREGUNTA_POR_DEFECTO = (
    "¿Soy totalmente responsable de los síntomas por ingerir alcohol de forma consciente?"
)
MENSAJE_CONFIGURACION = "Error de configuración; revisa las variables de entorno."
MENSAJE_BUILD = "Error al construir el índice."
MENSAJE_SIN_INDICE = "Índice no encontrado; ejecuta build primero."
MENSAJE_RESPUESTA = "Error al responder la pregunta."
MENSAJE_USO = "Uso: python -m app.rag.cli {build|ask [pregunta]}"


def _escribir_error(mensaje: str) -> None:
    sys.stderr.write(mensaje)


class FragmentosDiferidos:
    """Lee y fragmenta el corpus solo cuando se itera."""

    def __init__(self, ajustes):
        self.ajustes = ajustes
        self.contador = 0

    def __iter__(self):
        paginas = load_pages(self.ajustes.corpus_dir)
        for fragmento in chunk_pages(
            paginas, self.ajustes.chunk_size, self.ajustes.chunk_overlap
        ):
            self.contador += 1
            yield fragmento


class EmbedderDiferido:
    """Construye el embedder de Gemini solo ante la primera petición real."""

    def __init__(self, ajustes):
        self.ajustes = ajustes
        self.real = None

    def _cliente(self):
        if self.real is None:
            self.real = GeminiEmbedder(self.ajustes)
        return self.real

    def embed_documents(self, texts):
        return self._cliente().embed_documents(texts)

    def embed_query(self, text):
        return self._cliente().embed_query(text)


def _cantidad(indice, fragmentos: FragmentosDiferidos) -> int:
    try:
        return len(indice)
    except (TypeError, AttributeError):
        pass
    interno = getattr(getattr(indice, "index", None), "ntotal", None)
    if interno is not None:
        return int(interno)
    return fragmentos.contador


class Recuperador:
    """Adapta el índice al contrato ``search(query, k)`` usado por el grafo."""

    def __init__(self, indice, ajustes):
        self.indice = indice
        self.ajustes = ajustes

    def search(self, query, k=None):
        return retrieve(self.indice, query, k or self.ajustes.top_k)


class LlmDiferido:
    """Crea el LLM del entorno solo en la primera llamada al prompt."""

    def __init__(self, ajustes):
        self.ajustes = ajustes
        self.cliente = None

    def _construir(self):
        if self.ajustes.llm_provider == "google":
            from langchain_google_genai import ChatGoogleGenerativeAI

            return ChatGoogleGenerativeAI(
                model=self.ajustes.llm_model,
                google_api_key=self.ajustes.gemini_api_key,
            )
        if self.ajustes.llm_provider == "meta":
            from openai import OpenAI

            clave = os.environ.get("LLAMA_API_KEY")
            if not clave:
                raise ValueError("Falta variable de entorno obligatoria: LLAMA_API_KEY")
            return OpenAI(
                api_key=clave,
                base_url=self.ajustes.llama_base_url,
            )
        raise ValueError("Proveedor de LLM no válido")

    def __call__(self, prompt):
        if self.cliente is None:
            self.cliente = self._construir()
        if self.ajustes.llm_provider == "meta":
            respuesta = self.cliente.chat.completions.create(
                model=self.ajustes.llm_model,
                messages=[{"role": "user", "content": prompt}],
            )
            return str(respuesta.choices[0].message.content)
        respuesta = self.cliente.invoke(prompt)
        contenido = getattr(respuesta, "content", None)
        return str(contenido) if contenido is not None else str(respuesta)


def _build(ajustes) -> int:
    fragmentos = FragmentosDiferidos(ajustes)
    embedder = EmbedderDiferido(ajustes)
    try:
        indice = build_index(fragmentos, embedder, ajustes.index_dir)
        cantidad = _cantidad(indice, fragmentos)
        if cantidad == 0:
            _escribir_error(MENSAJE_BUILD)
            return 1
    except Exception:
        _escribir_error(MENSAJE_BUILD)
        return 1
    print(f"Índice construido con {cantidad} fragmentos.")
    return 0


def _ask(ajustes, argumentos) -> int:
    pregunta = " ".join(argumentos) if argumentos else PREGUNTA_POR_DEFECTO
    if not (Path(ajustes.index_dir) / "index.faiss").exists():
        _escribir_error(MENSAJE_SIN_INDICE)
        return 1

    embedder = EmbedderDiferido(ajustes)
    try:
        indice = load_index(ajustes.index_dir, embedder)
    except FileNotFoundError:
        _escribir_error(MENSAJE_SIN_INDICE)
        return 1
    except Exception:
        _escribir_error(MENSAJE_RESPUESTA)
        return 1

    recuperador = Recuperador(indice, ajustes)
    llm = LlmDiferido(ajustes)
    try:
        respuesta = run_rag(pregunta, recuperador, llm, ajustes)
    except Exception:
        _escribir_error(MENSAJE_RESPUESTA)
        return 1
    print(respuesta, end="")
    return 0


def main(argv=None) -> int:
    argumentos = list(sys.argv[1:] if argv is None else argv)
    if not argumentos or argumentos[0] not in ("build", "ask"):
        _escribir_error(MENSAJE_USO)
        return 2
    try:
        ajustes = Settings.from_env()
    except Exception:
        _escribir_error(MENSAJE_CONFIGURACION)
        return 1
    if argumentos[0] == "build":
        return _build(ajustes)
    return _ask(ajustes, argumentos[1:])


if __name__ == "__main__":
    raise SystemExit(main())
