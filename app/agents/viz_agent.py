"""Agente de visualización: filas → configuración de Chart.js + resumen.

Claude elige el tipo de gráfico y qué columnas usar; el código arma el JSON de Chart.js
con los valores reales, así los números del gráfico nunca pasan por el modelo.
"""

from __future__ import annotations

import json
from typing import Any

from ..llm import ask_structured
from ..schemas import QueryResult, SQLResult, VizResult, VizSpec
from .base import load_prompt

PIE_MAX_SLICES = 8
MAX_SCALE_RATIO = 10  # series con magnitudes más distintas que esto no comparten eje


def _pretty(column: str) -> str:
    return column.replace("_", " ").capitalize()


def table_config(title: str, result: QueryResult) -> dict[str, Any]:
    return {"type": "table", "title": title, "columns": result.columns, "rows": result.rows}


def _same_scale(values: list[str], index: dict[str, int], result: QueryResult) -> list[str]:
    """Un solo eje: descarta las series cuya magnitud no es comparable con la primera
    (p. ej. ingresos en millones junto a un margen en %)."""

    def peak(column: str) -> float:
        return max((abs(r[index[column]]) for r in result.rows if r[index[column]] is not None), default=0.0)

    reference = peak(values[0])
    if reference == 0:
        return values[:1]
    return [values[0]] + [c for c in values[1:]
                          if 1 / MAX_SCALE_RATIO <= peak(c) / reference <= MAX_SCALE_RATIO]


def build_chart(spec: VizSpec, result: QueryResult) -> tuple[str, dict[str, Any]]:
    """Convierte la especificación en un config de Chart.js; si no encaja con los datos, cae a tabla."""
    index = {c: i for i, c in enumerate(result.columns)}
    kind = spec.chart_type
    values: list[str] = []

    if kind != "table":
        values = [c for c in dict.fromkeys(spec.value_columns)
                  if c in index and c != spec.label_column and result.column_types[index[c]] == "numero"]
        if spec.label_column not in index or not values or len(result.rows) < 2:
            kind = "table"
        else:
            values = _same_scale(values, index, result)
        if kind == "pie":
            values = values[:1]
            column = values[0]
            if len(result.rows) > PIE_MAX_SLICES or any((r[index[column]] or 0) < 0 for r in result.rows):
                kind = "bar"

    if kind == "table":
        return "table", table_config(spec.title, result)

    label_i = index[spec.label_column]
    labels = ["(sin dato)" if r[label_i] is None else str(r[label_i]) for r in result.rows]
    datasets = []
    for column in values:
        dataset: dict[str, Any] = {"label": _pretty(column), "data": [r[index[column]] for r in result.rows]}
        if kind == "line":
            dataset.update({"tension": 0.25, "fill": False})
        datasets.append(dataset)

    options: dict[str, Any] = {
        "responsive": True,
        "plugins": {
            "title": {"display": True, "text": spec.title},
            "legend": {"display": kind == "pie" or len(datasets) > 1},
        },
    }
    if kind in ("bar", "line"):
        options["scales"] = {"y": {"beginAtZero": True}}
    return kind, {"type": kind, "data": {"labels": labels, "datasets": datasets}, "options": options}


def run(question: str, sql_result: SQLResult) -> VizResult:
    result = sql_result.result
    payload = {
        "pregunta": question,
        "que_calcula_la_consulta": sql_result.explanation,
        "columnas": [{"nombre": c, "tipo": t} for c, t in zip(result.columns, result.column_types)],
        "total_filas": len(result.rows),
        "truncado_a_500_filas": result.truncated,
        "filas": result.rows,
    }
    spec = ask_structured(
        system=load_prompt("viz_agent"),
        prompt=json.dumps(payload, ensure_ascii=False, default=str),
        output_model=VizSpec,
        effort="medium",
    )
    chart_type, chart = build_chart(spec, result)
    return VizResult(chart_type=chart_type, title=spec.title, chart=chart, summary=spec.summary.strip())
