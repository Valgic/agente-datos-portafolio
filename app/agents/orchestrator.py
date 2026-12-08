"""Orquestador: decide qué agentes llamar, en qué orden, y maneja los errores.

Flujo:
  1. Clasifica la pregunta (Claude): ¿se responde con los datos?
  2. Agente SQL. Si la consulta es rechazada o falla, reintenta una vez pasándole el error.
  3. Si hay filas, agente de visualización. Si este falla, devuelve los datos como tabla.
"""

from __future__ import annotations

from ..db import DatabaseUnavailable, describe_schema
from ..llm import LLMError, ask_structured
from ..schemas import AgentAnswer, RouteDecision, SQLResult
from . import sql_agent, viz_agent
from .base import load_prompt

MAX_SQL_ATTEMPTS = 2  # intento original + 1 reintento


def route_question(question: str) -> RouteDecision:
    system = load_prompt("orchestrator").replace("{schema}", describe_schema())
    return ask_structured(system=system, prompt=question, output_model=RouteDecision, effort="low", max_tokens=2000)


def _run_sql_with_retry(question: str, answer: AgentAnswer) -> SQLResult:
    previous_sql = previous_error = None
    for attempt in range(1, MAX_SQL_ATTEMPTS + 1):
        answer.attempts = attempt
        try:
            result = sql_agent.run(question, previous_sql=previous_sql, previous_error=previous_error)
        except sql_agent.SQLAgentError as e:
            answer.trace.append(f"agente SQL: intento {attempt} falló: {e.message}")
            if attempt == MAX_SQL_ATTEMPTS:
                raise
            previous_sql, previous_error = e.sql, e.message
            continue
        answer.trace.append(f"agente SQL: intento {attempt} correcto ({len(result.result.rows)} filas)")
        return result
    raise AssertionError("inalcanzable")


def answer_question(question: str) -> AgentAnswer:
    question = question.strip()
    answer = AgentAnswer(question=question)
    if not question:
        answer.summary = answer.error = "La pregunta está vacía."
        return answer

    try:
        decision = route_question(question)
        answer.trace.append(f"orquestador: ruta '{decision.route}' ({decision.reason})")
        if decision.route == "fuera_de_alcance":
            answer.status = "fuera_de_alcance"
            answer.summary = decision.reply or "Solo puedo responder preguntas sobre los datos de ventas."
            return answer

        try:
            sql_result = _run_sql_with_retry(question, answer)
        except sql_agent.CannotAnswer as e:
            answer.status = "no_respondible"
            answer.summary = str(e)
            answer.trace.append("agente SQL: la pregunta no se puede responder con el esquema")
            return answer
        except sql_agent.SQLAgentError as e:
            answer.sql, answer.error = e.sql, e.message
            answer.summary = ("No pude obtener los datos, ni siquiera después de reintentar. "
                              "Prueba a reformular la pregunta.")
            return answer

        result = sql_result.result
        answer.sql, answer.explanation = sql_result.sql, sql_result.explanation
        answer.columns, answer.rows, answer.truncated = result.columns, result.rows, result.truncated

        if not result.rows:
            answer.status = "sin_resultados"
            answer.summary = "La consulta se ejecutó correctamente pero no devolvió filas."
            return answer

        try:
            viz = viz_agent.run(question, sql_result)
        except LLMError as e:
            answer.trace.append(f"agente de visualización falló: {e}; se devuelve tabla")
            answer.status = "ok"
            answer.chart_type, answer.chart = "table", viz_agent.table_config("Resultados", result)
            answer.summary = sql_result.explanation
            return answer

        answer.trace.append(f"agente de visualización: gráfico '{viz.chart_type}'")
        answer.status = "ok"
        answer.chart_type, answer.chart, answer.summary = viz.chart_type, viz.chart, viz.summary
        return answer

    except DatabaseUnavailable as e:
        answer.summary = answer.error = str(e)
    except LLMError as e:
        answer.summary = answer.error = str(e)
    return answer
