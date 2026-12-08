"""Pruebas del flujo del orquestador con los agentes simulados (sin llamar a Claude ni a la base)."""

import unittest
from unittest import mock

from app.agents import orchestrator, sql_agent
from app.llm import LLMError
from app.schemas import QueryResult, RouteDecision, SQLResult, VizResult

DATA = RouteDecision(route="datos", reason="ok", reply="")
RESULT = SQLResult(
    sql="SELECT 1 AS n",
    explanation="calcula n",
    result=QueryResult(columns=["mes", "n"], column_types=["texto", "numero"], rows=[["a", 1], ["b", 2]],
                       truncated=False),
)
VIZ = VizResult(chart_type="bar", title="t", chart={"type": "bar"}, summary="resumen")


@mock.patch.object(orchestrator, "route_question", return_value=DATA)
class OrchestratorFlow(unittest.TestCase):
    def test_retry_passes_error_to_sql_agent(self, _route):
        failure = sql_agent.SQLAgentError("SELECT nope", "Error de PostgreSQL: column nope does not exist")
        with mock.patch.object(sql_agent, "run", side_effect=[failure, RESULT]) as run, \
             mock.patch.object(orchestrator.viz_agent, "run", return_value=VIZ):
            answer = orchestrator.answer_question("¿pregunta?")
        self.assertEqual(answer.status, "ok")
        self.assertEqual(answer.attempts, 2)
        second_call = run.call_args_list[1]
        self.assertEqual(second_call.kwargs["previous_sql"], "SELECT nope")
        self.assertIn("nope does not exist", second_call.kwargs["previous_error"])

    def test_gives_up_after_one_retry(self, _route):
        failure = sql_agent.SQLAgentError("SELECT x", "falla")
        with mock.patch.object(sql_agent, "run", side_effect=[failure, failure, RESULT]) as run:
            answer = orchestrator.answer_question("¿pregunta?")
        self.assertEqual(answer.status, "error")
        self.assertEqual(run.call_count, 2)

    def test_viz_failure_falls_back_to_table(self, _route):
        with mock.patch.object(sql_agent, "run", return_value=RESULT), \
             mock.patch.object(orchestrator.viz_agent, "run", side_effect=LLMError("caído")):
            answer = orchestrator.answer_question("¿pregunta?")
        self.assertEqual(answer.status, "ok")
        self.assertEqual(answer.chart_type, "table")

    def test_out_of_scope_skips_agents(self, route):
        route.return_value = RouteDecision(route="fuera_de_alcance", reason="saludo", reply="Hola")
        with mock.patch.object(sql_agent, "run") as run:
            answer = orchestrator.answer_question("hola")
        self.assertEqual(answer.status, "fuera_de_alcance")
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
