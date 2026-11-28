"""Embeddings Gemini, independientes del proveedor del LLM de respuesta.

El SDK se importa dentro del constructor: el módulo puede cargarse y probarse
sin dependencias de terceros instalados.
"""

from __future__ import annotations


class GeminiEmbedder:
    """Convierte textos en vectores usando solo la configuración de embeddings."""

    def __init__(self, settings):
        from langchain_google_genai import GoogleGenerativeAIEmbeddings

        self.cliente = GoogleGenerativeAIEmbeddings(
            google_api_key=settings.gemini_api_key,
            model=settings.embedding_model,
        )

    def embed_documents(self, texts):
        return self.cliente.embed_documents(texts)

    def embed_query(self, text):
        return self.cliente.embed_query(text)
