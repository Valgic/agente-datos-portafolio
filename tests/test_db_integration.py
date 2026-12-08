"""Pruebas de integración contra un PostgreSQL real con los datos de seed_data.py.

Claude está simulado: estas pruebas no gastan tokens. Solo leen la base.
Se activan con RUN_DB_TESTS=1 (el CI las corre contra un contenedor de PostgreSQL).
"""

import os
import unittest
from unittest import mock

import psycopg2

from app.agents import orchestrator
from app.db import _connect, describe_schema, run_readonly_query
from app.schemas import RouteDecision, SQLDraft, VizSpec

skip_without_db = unittest.skipUnless(os.getenv("RUN_DB_TESTS") == "1", "requiere RUN_DB_TESTS=1 y PostgreSQL")


@skip_without_db
class ReadOnlyDatabase(unittest.TestCase):
    def test_schema_describes_real_tables(self):
        schema = describe_schema()
        for table in ("customers", "products", "sales"):
            self.assertIn(f"Tabla {table}", schema)
        self.assertIn("sales.customer_id → customers.customer_id", schema)

    def test_results_are_capped_at_500_rows(self):
        result = run_readonly_query("SELECT sale_id FROM sales")
        self.assertEqual(len(result.rows), 500)
        self.assertTrue(result.truncated)

    def test_column_types_are_detected(self):
        result = run_readonly_query("SELECT sale_date, channel, total FROM sales LIMIT 1")
        self.assertEqual(result.column_types, ["fecha", "texto", "numero"])

    def test_connection_rejects_writes_even_without_validator(self):
        conn = _connect()
        try:
            with conn.cursor() as cur, self.assertRaises(psycopg2.errors.ReadOnlySqlTransaction):
                cur.execute("DELETE FROM sales")
        finally:
            conn.close()


@skip_without_db
class OrchestratorWithRealDatabase(unittest.TestCase):
    """Flujo completo con PostgreSQL real; Claude simulado con respuestas fijas."""

    def test_retry_fixes_a_real_postgres_error(self):
        responses = [
            RouteDecision(route="datos", reason="ok", reply=""),
            SQLDraft(answerable=True, sql="SELECT canal_inexistente FROM sales", explanation="x"),
            SQLDraft(answerable=True, explanation="Ingresos por canal",
                     sql="SELECT channel AS canal, SUM(total) AS ingresos FROM sales GROUP BY 1 ORDER BY 2 DESC"),
            VizSpec(chart_type="bar", title="Ingresos por canal", label_column="canal",
                    value_columns=["ingresos"], summary="Resumen."),
        ]
        prompts = []

        def fake_ask(*, system, prompt, output_model, **_):
            prompts.append(prompt)
            response = responses.pop(0)
            assert isinstance(response, output_model)
            return response

        with mock.patch("app.agents.orchestrator.ask_structured", fake_ask), \
             mock.patch("app.agents.sql_agent.ask_structured", fake_ask), \
             mock.patch("app.agents.viz_agent.ask_structured", fake_ask):
            answer = orchestrator.answer_question("¿Ingresos por canal?")

        self.assertEqual(answer.status, "ok", answer.error)
        self.assertEqual(answer.attempts, 2)
        self.assertIn("canal_inexistente", prompts[2])  # el reintento recibió el error real de PostgreSQL
        self.assertEqual(answer.chart["type"], "bar")
        self.assertEqual(len(answer.chart["data"]["labels"]), 3)


if __name__ == "__main__":
    unittest.main()
