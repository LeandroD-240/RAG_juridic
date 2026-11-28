"""Construcción, persistencia, carga y recuperación del índice vectorial.

FAISS se importa de forma perezosa. Las fábricas inyectadas en pruebas reciben
los vectores, metadatos, textos y el embedder ya calculados, de modo que no se
invoca dos veces a ``embed_documents`` y no se exigen métodos ausentes en el
backend falso.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable


@dataclass
class Retrieved:
    """Fragmento recuperado con su procedencia y similitud."""

    text: str
    source: str
    page: int
    score: float


def _fabrica_faiss(vectores, metadatos, textos, embedder):
    """Construye FAISS a partir de vectores ya calculados (importación perezosa)."""
    from langchain_community.vectorstores import FAISS

    desde_vectores = getattr(FAISS, "from_embeddings", None)
    if desde_vectores is not None:
        return desde_vectores(
            list(zip(textos, vectores)), embedding=embedder, metadatas=metadatos
        )
    desde_textos = getattr(FAISS, "from_texts", None)
    if desde_textos is not None:
        return desde_textos(list(textos), embedder, metadatas=metadatos)
    raise RuntimeError("La versión instalada de FAISS no expone una API de construcción conocida")


def build_index(
    chunks: Iterable,
    embedder,
    index_dir,
    backend_factory: Callable | None = None,
):
    """Genera los vectores una sola vez, construye el backend y lo persiste."""
    elementos = list(chunks)
    textos = [fragmento.text for fragmento in elementos]
    metadatos = [
        {"source": str(fragmento.source), "page": int(fragmento.page)}
        for fragmento in elementos
    ]
    try:
        vectores = embedder.embed_documents(textos)
        fabrica = backend_factory if backend_factory is not None else _fabrica_faiss
        backend = fabrica(vectores, metadatos, textos, embedder)
        backend.save_local(str(index_dir))
    except Exception:
        raise RuntimeError("Fallo al construir o persistir el índice vectorial") from None
    return backend


def load_index(index_dir, embedder, backend_factory: Callable | None = None):
    """Carga el índice persistido; no comprueba la ruta de antemano."""
    try:
        if backend_factory is not None:
            backend = backend_factory()
            return backend.load_local(str(index_dir), embedder=embedder)
        from langchain_community.vectorstores import FAISS

        return FAISS.load_local(
            str(index_dir), embedder, allow_dangerous_deserialization=True
        )
    except Exception:
        raise RuntimeError("Fallo al cargar el índice vectorial") from None


def retrieve(index, query: str, top_k: int) -> list[Retrieved]:
    """Devuelve hasta ``top_k`` resultados en el orden dado por el backend."""
    try:
        resultados = index.similarity_search_with_score(query, k=top_k)
        recuperados = []
        for documento, score in list(resultados)[:top_k]:
            metadatos = getattr(documento, "metadata", None) or {}
            recuperados.append(
                Retrieved(
                    text=getattr(documento, "page_content", "") or "",
                    source=str(metadatos.get("source", "")),
                    page=int(metadatos.get("page", 0) or 0),
                    score=float(score),
                )
            )
        return recuperados
    except Exception:
        raise RuntimeError("Fallo al recuperar fragmentos del índice") from None
