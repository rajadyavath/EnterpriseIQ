"""Bounded LangGraph orchestration: no arbitrary tools or external actions."""
import re
import sqlite3
from dataclasses import asdict
from pathlib import Path
from threading import BoundedSemaphore
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from src.llm.ollama import LocalModelError, OllamaClient
from src.rag.hybrid import HybridIndex
from src.security.sql import QuerySafetyError
from src.text_to_sql.engine import Generator, answer_sql

Route = Literal["auto", "sql", "rag", "hybrid"]


class State(TypedDict, total=False):
    question: str
    route: str
    sql_question: str
    rag_question: str
    structured: dict
    documents: dict
    result: dict


_POLICY = re.compile(r"\b(policy|policies|rules|guidelines|procedure|eligible|retention|return window)\b", re.I)
_MEASURE = re.compile(r"\b(how many|how much|total|count|average|trend|top \d+|sum|compare)\b", re.I)


def classify(question: str) -> str:
    if _POLICY.search(question):
        return "hybrid" if _MEASURE.search(question) else "rag"
    return "sql"


class EnterpriseAgent:
    def __init__(self, database_path: Path | None = None, *,
                 model: Generator | None = None, index: HybridIndex | None = None):
        self.database_path = database_path
        self.model = model if model is not None else OllamaClient()
        self.index = index if index is not None else HybridIndex.from_directory()
        self._model_slot = BoundedSemaphore(1)
        graph = StateGraph(State)
        graph.add_node("classify", self._route)
        graph.add_node("structured", self._sql)
        graph.add_node("documents", self._rag)
        graph.add_node("format_response", self._compose)
        graph.add_edge(START, "classify")
        graph.add_conditional_edges("classify",
            lambda state: "documents" if state["route"] == "rag" else "structured",
            {"documents": "documents", "structured": "structured"})
        graph.add_conditional_edges("structured",
            lambda state: "documents" if state["route"] == "hybrid" else "format_response",
            {"documents": "documents", "format_response": "format_response"})
        graph.add_edge("documents", "format_response")
        graph.add_edge("format_response", END)
        self._graph = graph.compile()

    def _route(self, state: State) -> dict:
        question = state["question"]
        route = classify(question) if state["route"] == "auto" else state["route"]
        parts = re.split(r"\s*(?:[;\n]|\band\s+(?:also\s+)?what\b)\s*", question,
                         maxsplit=1, flags=re.I)
        if route == "hybrid" and len(parts) == 2 and all(parts):
            sql_question, rag_question = (parts[::-1] if _POLICY.search(parts[0])
                                         and not _MEASURE.search(parts[0]) else parts)
        else:
            sql_question = rag_question = question
        return {"route": route, "sql_question": sql_question, "rag_question": rag_question}

    def _sql(self, state: State) -> dict:
        if not self._model_slot.acquire(blocking=False):
            return {"structured": {"status": "unavailable", "answer": "The local model is busy. Try again shortly."}}
        try:
            result = answer_sql(state["sql_question"], self.model, self.database_path)
            if result is None:
                value = {"status": "abstained", "answer": "The available tables do not answer this question."}
            else:
                sql, query = result
                if not query.rows:
                    answer = "The query returned no rows."
                elif len(query.rows) == 1 and len(query.columns) == 1:
                    answer = f"{query.columns[0]}: {query.rows[0][0]}"
                else:
                    answer = f"The query returned {len(query.rows)} rows."
                if query.truncated:
                    answer += " Only the first page is shown."
                value = {"status": "ok", "answer": answer, "sql": sql,
                         "columns": list(query.columns), "rows": [list(row) for row in query.rows],
                         "truncated": query.truncated}
        except QuerySafetyError:
            value = {"status": "blocked", "answer": "The proposed query could not be safely executed."}
        except (LocalModelError, sqlite3.Error):
            value = {"status": "unavailable", "answer": "The local model or database is unavailable."}
        finally:
            self._model_slot.release()
        return {"structured": value}

    def _rag(self, state: State) -> dict:
        hits = self.index.search(state["rag_question"], top_k=3)
        if not hits:
            return {"documents": {"status": "abstained", "answer": "No relevant policy evidence was found.",
                                  "evidence": []}}
        best = hits[0]
        return {"documents": {
            "status": "ok",
            "answer": f"Top policy excerpt ({best.source}, lines {best.start_line}-{best.end_line}):\n{best.text}",
            "evidence": [asdict(hit) for hit in hits],
        }}

    def _compose(self, state: State) -> dict:
        route = state["route"]
        if route != "hybrid":
            return {"result": {"route": route, **state["structured" if route == "sql" else "documents"]}}
        sql, doc = state["structured"], state["documents"]
        statuses = (sql["status"], doc["status"])
        if statuses == ("ok", "ok"):
            status = "ok"
        elif "ok" in statuses:
            status = "partial"
        else:
            status = sql["status"] if sql["status"] != "abstained" else doc["status"]
        return {"result": {**sql, "route": "hybrid", "status": status,
                           "answer": f"Data: {sql['answer']}\n\nPolicy: {doc['answer']}",
                           "evidence": doc["evidence"],
                           "component_status": {"sql": sql["status"], "rag": doc["status"]}}}

    def ask(self, question: str, route: Route = "auto") -> dict:
        if not isinstance(question, str) or not 1 <= len(question.strip()) <= 1200:
            raise ValueError("Question must contain 1 to 1,200 characters")
        if route not in {"auto", "sql", "rag", "hybrid"}:
            raise ValueError("Unknown route")
        with tracing_context(enabled=False):
            return self._graph.invoke({"question": question.strip(), "route": route},
                                      config={"recursion_limit": 8})["result"]
