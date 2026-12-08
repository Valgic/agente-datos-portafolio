"""Configuración leída del .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL = "claude-opus-5-5"


@dataclass(frozen=True)
class Settings:
    claude_model: str
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    sql_max_rows: int
    sql_timeout_ms: int


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    load_dotenv(ROOT / ".env")  # también deja ANTHROPIC_API_KEY en el entorno para el SDK

    # Si existe un rol de solo lectura para el agente, se usa; si no, las credenciales principales
    # (la conexión igualmente se abre en modo READ ONLY).
    agent_user = os.getenv("SQL_AGENT_DB_USER")
    if agent_user:
        user, password = agent_user, os.environ["SQL_AGENT_DB_PASSWORD"]
    else:
        user, password = os.environ["POSTGRES_USER"], os.environ["POSTGRES_PASSWORD"]

    return Settings(
        claude_model=os.getenv("CLAUDE_MODEL") or DEFAULT_MODEL,
        db_host=os.getenv("POSTGRES_HOST", "localhost"),
        db_port=int(os.getenv("POSTGRES_PORT", "5432")),
        db_name=os.environ["POSTGRES_DB"],
        db_user=user,
        db_password=password,
        sql_max_rows=min(int(os.getenv("SQL_MAX_ROWS", "500")), 500),
        sql_timeout_ms=int(os.getenv("SQL_TIMEOUT_MS", "10000")),
    )
