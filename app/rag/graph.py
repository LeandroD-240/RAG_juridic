"""Orquestación RAG: recuperación, contexto fundamentado y respuesta.

LangGraph se importa de forma perezosa solo en ``build_graph``. ``run_rag`` y
los nodos del grafo comparten la misma lógica: cambiar el proveedor del LLM no
refactoriza la recuperación ni el formato de citas.
"""

from __future__ import annotations

from typing import Callable, TypedDict

SIN_EVIDENCIA = (
    "No hay evidencia suficiente en el corpus para responder. "
    "Esta respuesta requiere supervisión humana.\n"
)
ADVERTENCIA = "ADVERTENCIA: Esta respuesta requiere revisión por supervisión humana."


class EstadoRag(TypedDict, total=False):
    """Estado que fluye por el grafo RAG."""

    question: str
    resultados: list
    answer: str


def _texto_fragmento(fragmento) -> str:
    return str(getattr(fragmento, "text", "") or "")


def _hay_evidencia(resultados) -> bool:
    """Suficiencia observable: algún texto no vacío, sin umbrales inventados."""
    return any(_texto_fragmento(fragmento).strip() for fragmento in (resultados or []))


def _texto_respuesta(respuesta) -> str:
    contenido = getattr(respuesta, "content", None)
    return str(contenido) if contenido is not None else str(respuesta)


def _contexto(question: str, resultados) -> str:
    bloques = [
        "[{}] Fuente: {} | Página: {}\n{}".format(
            indice,
            getattr(fragmento, "source", ""),
            getattr(fragmento, "page", ""),
            _texto_fragmento(fragmento),
        )
        for indice, fragmento in enumerate(resultados, 1)
    ]
    return (
        "Responde solo con el contexto recuperado; no inventes contenido jurídico "
        "y recuerda que la salida requiere revisión humana.\n\n"
        f"Pregunta:\n{question}\n\n"
        "Contexto recuperado:\n" + "\n\n".join(bloques) + "\n"
    )


def _responder(question: str, resultados, llm) -> str:
    """Genera la salida literal con citas o el texto de ausencia de evidencia."""
    if not _hay_evidencia(resultados):
        return SIN_EVIDENCIA

    prompt = _contexto(question, resultados)
    respuesta = _texto_respuesta(llm(prompt))

    fuentes_unicas = dict.fromkeys(
        (str(getattr(fragmento, "source", "")), getattr(fragmento, "page", ""))
        for fragmento in resultados
    )
    citas = "\n".join(
        f"- {source} (página {page})" for source, page in fuentes_unicas
    )
    return f"RESPUESTA:\n{respuesta}\n\nFUENTES:\n{citas}\n\n{ADVERTENCIA}\n"


def run_rag(question: str, retriever, llm, settings) -> str:
    """Recupera una vez, invoca al LLM si hay evidencia y devuelve la salida."""
    resultados = retriever.search(question, settings.top_k)
    return _responder(question, resultados or [], llm)


def build_graph(retriever, llm, settings, graph_factory: Callable | None = None):
    """Construye el flujo recuperar → generar y devuelve el grafo compilado."""
    if graph_factory is not None:
        grafo = graph_factory()
        fin = "__end__"
    else:
        from langgraph.graph import END, StateGraph

        grafo = StateGraph(EstadoRag)
        fin = END

    def recuperar(estado: EstadoRag) -> dict:
        return {
            "resultados": retriever.search(estado.get("question", ""), settings.top_k)
        }

    def generar(estado: EstadoRag) -> dict:
        return {
            "answer": _responder(
                estado.get("question", ""), estado.get("resultados") or [], llm
            )
        }

    grafo.add_node("recuperar", recuperar)
    grafo.add_node("generar", generar)
    grafo.add_edge("recuperar", "generar")
    grafo.set_entry_point("recuperar")
    grafo.add_edge("generar", fin)
    return grafo.compile()
