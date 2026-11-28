"""Configuración del núcleo RAG leída exclusivamente del entorno.

No se guardan credenciales: solo se leen variables de entorno y se validan.
Los mensajes de error nombran variables, nunca valores.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

RAIZ = Path(__file__).resolve().parents[2]
CORPUS_POR_DEFECTO = RAIZ / "Leyes oficiales"
INDICE_POR_DEFECTO = RAIZ / "vectorstore"
CHUNK_SIZE_POR_DEFECTO = 1000
CHUNK_OVERLAP_POR_DEFECTO = 200
TOP_K_POR_DEFECTO = 5
ALIAS_GOOGLE = frozenset({"google", "gemini"})
ALIAS_META = frozenset({"meta", "llama"})


def _cargar_env_simple(destino: Path) -> None:
    """Reserva sin dependencias: lee ``CLAVE=valor`` y respeta lo exportado."""
    if not destino.is_file():
        return
    for linea in destino.read_text(encoding="utf-8").splitlines():
        texto = linea.strip()
        if not texto or texto.startswith("#") or "=" not in texto:
            continue
        clave, valor = texto.split("=", 1)
        clave, valor = clave.strip(), valor.strip().strip("\"'")
        if clave and valor:
            os.environ.setdefault(clave, valor)


def cargar_env(ruta: str | Path | None = None) -> None:
    """Carga el ``.env`` local sin sobrescribir variables ya exportadas.

    ``python-dotenv`` se usa si está disponible; si no, basta el lector de
    reserva. En ningún caso se imprimen valores de credenciales.
    """
    destino = Path(ruta) if ruta is not None else RAIZ / ".env"
    try:
        from dotenv import load_dotenv
    except ImportError:
        pass
    else:
        load_dotenv(dotenv_path=str(destino), override=False)
    _cargar_env_simple(destino)


cargar_env()


@dataclass
class Settings:
    """Parámetros del pipeline. ``gemini_api_key`` nunca aparece en repr/str."""

    corpus_dir: Path
    index_dir: Path
    gemini_api_key: str = field(repr=False)
    embedding_model: str
    llm_provider: str
    llm_model: str
    llama_base_url: str | None
    chunk_size: int
    chunk_overlap: int
    top_k: int

    def __str__(self) -> str:
        return repr(self)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        """Construye la configuración desde ``env`` o, por defecto, ``os.environ``."""
        entorno = os.environ if env is None else env

        def valor(nombre: str, defecto=None):
            encontrado = entorno.get(nombre, defecto)
            return defecto if encontrado is None or encontrado == "" else encontrado

        def obligatoria(nombre: str) -> str:
            encontrado = valor(nombre)
            if encontrado is None:
                raise ValueError(f"Falta variable de entorno obligatoria: {nombre}")
            return str(encontrado)

        def entero(nombre: str, defecto: int) -> int:
            encontrado = valor(nombre)
            if encontrado is None:
                return defecto
            try:
                return int(str(encontrado).strip())
            except (TypeError, ValueError):
                raise ValueError(f"Variable de entorno entera no válida: {nombre}") from None

        proveedor_crudo = str(valor("MODEL_PROVIDER", "google")).strip().lower()
        if proveedor_crudo in ALIAS_GOOGLE:
            proveedor = "google"
        elif proveedor_crudo in ALIAS_META:
            proveedor = "meta"
        else:
            raise ValueError("Proveedor no válido. Alias admitidos: google, gemini, meta, llama")

        nombre_modelo = "GEMINI_MODEL" if proveedor == "google" else "LLAMA_MODEL"
        chunk_size = entero("RAG_CHUNK_SIZE", CHUNK_SIZE_POR_DEFECTO)
        chunk_overlap = entero("RAG_CHUNK_OVERLAP", CHUNK_OVERLAP_POR_DEFECTO)
        top_k = entero("RAG_TOP_K", TOP_K_POR_DEFECTO)

        if chunk_size <= 0:
            raise ValueError("RAG_CHUNK_SIZE debe ser un entero positivo")
        if chunk_overlap < 0:
            raise ValueError("RAG_CHUNK_OVERLAP no puede ser negativo")
        if chunk_overlap >= chunk_size:
            raise ValueError("RAG_CHUNK_OVERLAP debe ser menor que RAG_CHUNK_SIZE")
        if top_k <= 0:
            raise ValueError("RAG_TOP_K debe ser un entero positivo")

        return cls(
            corpus_dir=Path(valor("RAG_CORPUS_DIR", CORPUS_POR_DEFECTO)),
            index_dir=Path(valor("RAG_INDEX_DIR", INDICE_POR_DEFECTO)),
            gemini_api_key=obligatoria("GEMINI_API_KEY"),
            embedding_model=obligatoria("GEMINI_EMBEDDING_MODEL"),
            llm_provider=proveedor,
            llm_model=obligatoria(nombre_modelo),
            llama_base_url=valor("LLAMA_BASE_URL"),
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            top_k=top_k,
        )
