"""Descubrimiento, extracción y fragmentación del corpus de PDF.

Las dependencias de terceros se importan dentro de las funciones que las
necesitan, para que el módulo funcione sin SDKs instalados cuando se inyecta
un cargador de prueba.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable


@dataclass
class PageDoc:
    """Texto de una página con la procedencia del PDF y su número."""

    text: str
    source: str | Path
    page: int


@dataclass
class Chunk:
    """Fragmento de texto listo para indexar, con su procedencia."""

    text: str
    source: str | Path
    page: int


def discover_pdfs(corpus_dir: str | Path) -> list[Path]:
    """Devuelve solo los archivos ``.pdf`` del directorio, en orden por nombre."""
    raiz = Path(corpus_dir)
    if not raiz.is_dir():
        raise FileNotFoundError(f"Directorio de corpus no encontrado: {raiz}")
    return sorted(
        (
            ruta
            for ruta in raiz.iterdir()
            if ruta.is_file() and ruta.suffix.lower() == ".pdf"
        ),
        key=lambda ruta: ruta.name,
    )


def load_pages(
    corpus_dir: str | Path,
    loader_factory: Callable[[Path], object] | None = None,
) -> list[PageDoc]:
    """Extrae las páginas de cada PDF conservando ``source`` y ``page``.

    Con un ``loader_factory`` inyectado se conservan los valores devueltos.
    En la ruta real, PyPDFLoader numera las páginas desde cero y se suma uno.
    """
    paginas: list[PageDoc] = []
    for ruta in discover_pdfs(corpus_dir):
        if loader_factory is None:  # importación perezosa: sin SDKs en las pruebas
            from langchain_community.document_loaders import PyPDFLoader

            cargador = PyPDFLoader(str(ruta))
            ajuste_pagina = 1
        else:
            cargador = loader_factory(ruta)
            ajuste_pagina = 0

        documentos = cargador.load()
        for documento in documentos:
            metadatos = getattr(documento, "metadata", None) or {}
            texto = getattr(documento, "page_content", "") or ""
            fuente = metadatos.get("source", ruta)
            try:
                pagina = int(metadatos.get("page", 0)) + ajuste_pagina
            except (TypeError, ValueError):
                pagina = ajuste_pagina
            paginas.append(PageDoc(texto, fuente, pagina))
    return paginas


def chunk_pages(
    pages: Iterable[PageDoc], chunk_size: int, overlap: int
) -> list[Chunk]:
    """Ventana deslizante por caracteres sobre cada página.

    El paso es ``chunk_size - overlap``; si el solape es inválido se recorta a
    un valor seguro para evitar bucles infinitos. La salida es reproducible y
    omite fragmentos formados solo por espacios.
    """
    tamaño = int(chunk_size)
    if tamaño <= 0:
        raise ValueError("chunk_size debe ser positivo")
    solape = max(0, int(overlap))
    solape = min(solape, tamaño - 1)
    paso = tamaño - solape

    fragmentos: list[Chunk] = []
    for pagina in pages:
        texto = pagina.text or ""
        if not texto:
            continue
        inicio = 0
        while inicio < len(texto):
            fin = min(inicio + tamaño, len(texto))
            trozo = texto[inicio:fin]
            if trozo.strip():
                fragmentos.append(Chunk(trozo, pagina.source, pagina.page))
            if fin >= len(texto):
                break
            inicio += paso
    return fragmentos
