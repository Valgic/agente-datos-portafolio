"""Estructuras que intercambian los agentes.

- Modelos Pydantic: formato de salida estructurada que se exige a Claude.
- Dataclasses: resultados internos entre agentes y respuesta final del orquestador.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field

# ---------- Salidas de Claude (structured outputs) ----------


class RouteDecision(BaseModel):
    route: Literal["datos", "fuera_de_alcance"] = Field(
        description="'datos' si se responde consultando la base; 'fuera_de_alcance' en otro caso."
    )
    reason: str = Field(description="Una frase corta que justifica la ruta.")
    reply: str = Field(
        description="Solo para 'fuera_de_alcance': respuesta breve al usuario. Vacío si la ruta es 'datos'."
    )


class SQLDraft(BaseModel):
    answerable: bool = Field(description="false si la pregunta no se puede responder con el esquema.")
    sql: str = Field(description="Una sola consulta SELECT/WITH para PostgreSQL. Vacío si answerable es false.")
    explanation: str = Field(description="Una frase en español: qué calcula la consulta o qué datos faltan.")


class VizSpec(BaseModel):
    chart_type: Literal["bar", "line", "pie", "table"]
    title: str = Field(description="Título corto en español.")
    label_column: str = Field(description="Nombre exacto de la columna para etiquetas / eje X.")
    value_columns: list[str] = Field(description="Nombres exactos de columnas numéricas a graficar.")
    summary: str = Field(description="2-3 frases en español con el hallazgo principal y cifras concretas.")


# ---------- Resultados internos ----------

ColumnType = Literal["numero", "fecha", "texto"]


@dataclass
class QueryResult:
    columns: list[str]
    column_types: list[ColumnType]
    rows: list[list[Any]]
    truncated: bool


@dataclass
class SQLResult:
    sql: str
    explanation: str
    result: QueryResult


@dataclass
class VizResult:
    chart_type: str
    title: str
    chart: dict[str, Any]
    summary: str


Status = Literal["ok", "sin_resultados", "no_respondible", "fuera_de_alcance", "error"]


@dataclass
class AgentAnswer:
    question: str
    status: Status = "error"
    summary: str = ""
    sql: str | None = None
    explanation: str | None = None
    columns: list[str] = field(default_factory=list)
    rows: list[list[Any]] = field(default_factory=list)
    truncated: bool = False
    chart_type: str | None = None
    chart: dict[str, Any] | None = None
    attempts: int = 0
    error: str | None = None
    trace: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
