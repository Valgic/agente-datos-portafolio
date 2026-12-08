"""API FastAPI de "Pregúntale a tus datos" y servidor del frontend.

Ejecutar:  .venv\\Scripts\\uvicorn app.main:app --reload
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .agents.orchestrator import answer_question
from .config import ROOT, get_settings
from .db import DatabaseUnavailable, describe_schema
from .examples import EXAMPLE_QUESTIONS

FRONTEND_DIR = ROOT / "frontend"
logger = logging.getLogger("agente_datos")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Precarga el esquema para que la primera pregunta no pague ese costo.

    try:
        await run_in_threadpool(describe_schema)
    except DatabaseUnavailable as e:
        logger.warning("Base de datos no disponible al arrancar: %s", e)
    yield


app = FastAPI(title="Pregúntale a tus datos", version="0.1.0", lifespan=lifespan)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500, description="Pregunta en español sobre los datos de ventas.")


@app.get("/api/health")
def health() -> dict[str, str]:
    try:
        describe_schema()
        database = "ok"
    except DatabaseUnavailable:
        database = "no disponible"
    return {"status": "ok" if database == "ok" else "degradado", "model": get_settings().claude_model,
            "database": database}


@app.get("/api/examples")
def examples() -> list[str]:
    return EXAMPLE_QUESTIONS


@app.post("/api/ask")
def ask(request: AskRequest) -> dict[str, Any]:
    # Función síncrona a propósito: FastAPI la ejecuta en un hilo y no bloquea el event loop.
    try:
        answer = answer_question(request.question)
    except Exception as e:
        logger.exception("Error inesperado procesando la pregunta")
        raise HTTPException(status_code=500, detail="Error interno al procesar la pregunta.") from e
    return answer.to_dict()


app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")
