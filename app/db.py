"""Acceso a PostgreSQL: conexión de solo lectura, ejecución acotada y lectura del esquema real."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from functools import lru_cache
from typing import Any

import psycopg2
from psycopg2 import sql as pgsql

from .config import get_settings
from .schemas import ColumnType, QueryResult

NUMERIC_OIDS = {20, 21, 23, 700, 701, 1700}  # int8, int2, int4, float4, float8, numeric
DATE_OIDS = {1082, 1114, 1184}  # date, timestamp, timestamptz
SAMPLE_VALUES_MAX = 15  # columnas de texto con pocos valores distintos: se listan en el esquema


class DatabaseUnavailable(RuntimeError):
    """No hay conexión con la base (reintentar con el modelo no sirve)."""


def _connect():
    s = get_settings()
    try:
        conn = psycopg2.connect(
            host=s.db_host, port=s.db_port, dbname=s.db_name, user=s.db_user, password=s.db_password,
            connect_timeout=5, application_name="agente_sql",
        )
    except psycopg2.OperationalError as e:
        raise DatabaseUnavailable(f"No se pudo conectar a PostgreSQL en {s.db_host}:{s.db_port}.") from e
    conn.set_session(readonly=True, autocommit=False)  # toda transacción es READ ONLY
    return conn


def to_jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    if isinstance(value, (memoryview, bytes)):
        return "<binario>"
    return value


def _column_type(type_code: int) -> ColumnType:
    if type_code in NUMERIC_OIDS:
        return "numero"
    if type_code in DATE_OIDS:
        return "fecha"
    return "texto"


def run_readonly_query(query: str) -> QueryResult:
    """Ejecuta una consulta ya validada, en transacción de solo lectura, con timeout y límite de filas."""
    s = get_settings()
    # Se pide una fila extra para saber si el resultado se truncó.
    wrapped = f"SELECT * FROM (\n{query}\n) AS agent_query LIMIT {s.sql_max_rows + 1}"
    conn = _connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = %s", (s.sql_timeout_ms,))
            cur.execute(wrapped)
            columns = [d.name for d in cur.description]
            types = [_column_type(d.type_code) for d in cur.description]
            rows = cur.fetchall()
    finally:
        conn.close()  # sin commit: la transacción se descarta

    truncated = len(rows) > s.sql_max_rows
    rows = [[to_jsonable(v) for v in row] for row in rows[: s.sql_max_rows]]
    return QueryResult(columns=columns, column_types=types, rows=rows, truncated=truncated)


@lru_cache(maxsize=1)
def describe_schema() -> str:
    """Describe las tablas del esquema public tal como están en la base (columnas, tipos,
    comentarios, relaciones, valores de ejemplo y rangos de fechas)."""
    conn = _connect()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT c.table_name, c.column_name, c.data_type,
                       obj_description(format('%I.%I', c.table_schema, c.table_name)::regclass, 'pg_class')
                FROM information_schema.columns c
                JOIN information_schema.tables t USING (table_schema, table_name)
                WHERE c.table_schema = 'public' AND t.table_type = 'BASE TABLE'
                ORDER BY c.table_name, c.ordinal_position
            """)
            columns = cur.fetchall()

            cur.execute("""
                SELECT kcu.table_name, kcu.column_name, ccu.table_name, ccu.column_name
                FROM information_schema.table_constraints tc
                JOIN information_schema.key_column_usage kcu
                  ON tc.constraint_name = kcu.constraint_name AND tc.table_schema = kcu.table_schema
                JOIN information_schema.constraint_column_usage ccu
                  ON tc.constraint_name = ccu.constraint_name AND tc.table_schema = ccu.table_schema
                WHERE tc.constraint_type = 'FOREIGN KEY' AND tc.table_schema = 'public'
                ORDER BY 1, 2
            """)
            foreign_keys = cur.fetchall()

            lines: list[str] = []
            current_table = None
            for table, column, data_type, comment in columns:
                if table != current_table:
                    lines.append(f"\nTabla {table}" + (f" — {comment}" if comment else ""))
                    current_table = table
                detail = ""
                ident_t, ident_c = pgsql.Identifier(table), pgsql.Identifier(column)
                if data_type in ("text", "character varying"):
                    cur.execute(pgsql.SQL("SELECT COUNT(DISTINCT {c}) FROM {t}").format(c=ident_c, t=ident_t))
                    if cur.fetchone()[0] <= SAMPLE_VALUES_MAX:
                        cur.execute(pgsql.SQL("SELECT DISTINCT {c} FROM {t} ORDER BY 1").format(c=ident_c, t=ident_t))
                        detail = "  valores: " + ", ".join(str(r[0]) for r in cur.fetchall())
                elif data_type in ("date", "timestamp without time zone", "timestamp with time zone"):
                    cur.execute(pgsql.SQL("SELECT MIN({c}), MAX({c}) FROM {t}").format(c=ident_c, t=ident_t))
                    lo, hi = cur.fetchone()
                    detail = f"  rango: {lo} a {hi}"
                lines.append(f"  - {column} ({data_type}){detail}")

            if foreign_keys:
                lines.append("\nRelaciones:")
                lines.extend(f"  - {t}.{c} → {rt}.{rc}" for t, c, rt, rc in foreign_keys)
    finally:
        conn.close()
    return "\n".join(lines).strip()
