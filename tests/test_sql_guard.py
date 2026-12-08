"""Pruebas del validador de SQL. Ejecutar: .venv\\Scripts\\python -m unittest discover tests"""

import unittest

from app.agents.sql_guard import SQLGuardError, validate_select


class AllowedQueries(unittest.TestCase):
    def test_simple_select(self):
        self.assertEqual(validate_select("SELECT 1;"), "SELECT 1")

    def test_cte(self):
        validate_select("WITH m AS (SELECT date_trunc('month', sale_date) mes FROM sales) SELECT * FROM m")

    def test_parenthesized(self):
        validate_select("(SELECT 1) UNION ALL (SELECT 2)")

    def test_keyword_inside_string_is_ok(self):
        validate_select("SELECT 'DROP TABLE sales; DELETE' AS texto")

    def test_comments_removed(self):
        out = validate_select("SELECT region -- delete everything\nFROM customers /* drop */")
        self.assertNotIn("delete", out.lower())
        self.assertNotIn("drop", out.lower())

    def test_identifier_containing_keyword(self):
        validate_select("SELECT last_update, created_at FROM t")


class RejectedQueries(unittest.TestCase):
    CASES = [
        "INSERT INTO sales VALUES (1)",
        "UPDATE sales SET total = 0",
        "DELETE FROM sales",
        "DROP TABLE sales",
        "ALTER TABLE sales ADD COLUMN x int",
        "TRUNCATE sales",
        "SELECT 1; DROP TABLE sales",
        "SELECT 1; SELECT 2",
        "WITH d AS (DELETE FROM sales RETURNING *) SELECT * FROM d",
        "SELECT * INTO copia FROM sales",
        "SELECT pg_sleep(10)",
        'SELECT "pg_sleep"(10)',
        "SELECT * FROM pg_catalog.pg_user",
        "SELECT * FROM information_schema.tables",
        "SELECT query_to_xml('delete from sales', true, true, '')",
        "SELECT $$x$$",
        "SELECT E'\\'' ; DROP TABLE sales; --'",
        "SELECT * FROM sales FOR UPDATE",
        "COPY sales TO '/tmp/x'",
        "EXPLAIN ANALYZE DELETE FROM sales",
        "SELECT 'sin cerrar",
        "SELECT 1 /* sin cerrar",
        "",
        "   ;  ",
    ]

    def test_rejected(self):
        for sql in self.CASES:
            with self.subTest(sql=sql), self.assertRaises(SQLGuardError):
                validate_select(sql)


if __name__ == "__main__":
    unittest.main()
