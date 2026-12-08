"""Agente SQL: pregunta en español → consulta SELECT validada → filas."""

from __future__ import annotations

import psycopg2

from ..db import describe_schema, run_readonly_query
from ..llm import ask_structured
from ..schemas import SQLDraft, SQLResult
from .base import load_prompt
from .sql_guard import SQLGuardError, validate_select


class CannotAnswer(Exception):
    """El esquema no tiene los datos necesarios para la pregunta."""


class SQLAgentError(Exception):
    """La consulta generada fue rechazada o falló al ejecutarse (se puede reintentar)."""

    def __init__(self, sql: str, message: str):
        super().__init__(message)
        self.sql = sql
        self.message = message


def _system_prompt() -> str:
    return load_prompt("sql_agent").replace("{schema}", describe_schema())


def generate_sql(question: str, previous_sql: str | None = None, previous_error: str | None = None) -> SQLDraft:
    prompt = f"Pregunta: {question}"
    if previous_sql is not None and previous_error is not None:
        prompt += (
            "\n\nTu intento anterior falló. Corrige la causa del error.\n"
            f"Consulta anterior:\n```sql\n{previous_sql}\n```\n"
            f"Error: {previous_error}"
        )
    return ask_structured(system=_system_prompt(), prompt=prompt, output_model=SQLDraft, effort="medium")


def _pg_message(error: psycopg2.Error) -> str:
    text = (error.pgerror or str(error)).strip()
    return " ".join(line.strip() for line in text.splitlines() if line.strip())


def run(question: str, previous_sql: str | None = None, previous_error: str | None = None) -> SQLResult:
    draft = generate_sql(question, previous_sql, previous_error)
    if not draft.answerable:
        raise CannotAnswer(draft.explanation)

    try:
        safe_sql = validate_select(draft.sql)
    except SQLGuardError as e:
        raise SQLAgentError(draft.sql, f"Consulta rechazada por el validador: {e}") from e

    try:
        result = run_readonly_query(safe_sql)
    except psycopg2.Error as e:
        raise SQLAgentError(safe_sql, f"Error de PostgreSQL: {_pg_message(e)}") from e

    return SQLResult(sql=safe_sql, explanation=draft.explanation, result=result)
