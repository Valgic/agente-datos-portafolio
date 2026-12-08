"""Prueba por consola del sistema multi-agente.

Uso:
    .venv\\Scripts\\python scripts\\ask_demo.py                  # 3 preguntas de ejemplo
    .venv\\Scripts\\python scripts\\ask_demo.py "tu pregunta"    # preguntas propias
    .venv\\Scripts\\python scripts\\ask_demo.py --chart          # muestra también el JSON de Chart.js
"""

from __future__ import annotations

import argparse
import json
import sys
import textwrap
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.agents.orchestrator import answer_question  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.examples import EXAMPLE_QUESTIONS as ALL_EXAMPLES  # noqa: E402

EXAMPLE_QUESTIONS = ALL_EXAMPLES[:3]
MAX_ROWS_SHOWN = 12


def _fmt(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:,.2f}"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def print_table(columns: list[str], rows: list[list]) -> None:
    shown = [[_fmt(v) for v in row] for row in rows[:MAX_ROWS_SHOWN]]
    widths = [max(len(c), *(len(r[i]) for r in shown)) for i, c in enumerate(columns)]
    print("  " + " | ".join(c.ljust(w) for c, w in zip(columns, widths)))
    print("  " + "-+-".join("-" * w for w in widths))
    for row in shown:
        print("  " + " | ".join(v.rjust(w) if v[:1].isdigit() or v[:1] == "-" else v.ljust(w)
                                for v, w in zip(row, widths)))
    if len(rows) > MAX_ROWS_SHOWN:
        print(f"  ... ({len(rows) - MAX_ROWS_SHOWN} filas más)")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Prueba por consola de 'Pregúntale a tus datos'.")
    parser.add_argument("questions", nargs="*", help="Preguntas (por defecto, 3 de ejemplo).")
    parser.add_argument("--chart", action="store_true", help="Muestra el JSON de Chart.js.")
    args = parser.parse_args()

    print(f"Modelo: {get_settings().claude_model}")
    for n, question in enumerate(args.questions or EXAMPLE_QUESTIONS, start=1):
        print("\n" + "=" * 90)
        print(f"[{n}] {question}")
        print("=" * 90)
        start = time.perf_counter()
        answer = answer_question(question)
        elapsed = time.perf_counter() - start

        print(f"Estado: {answer.status} | intentos SQL: {answer.attempts} | {elapsed:.1f} s")
        for step in answer.trace:
            print(f"  · {step}")
        if answer.sql:
            print("\nSQL generado:")
            print(textwrap.indent(answer.sql, "  "))
        if answer.rows:
            extra = ", truncado a 500" if answer.truncated else ""
            print(f"\nResultados ({len(answer.rows)} filas{extra}):")
            print_table(answer.columns, answer.rows)
        if answer.chart_type:
            print(f"\nGráfico: {answer.chart_type}")
            if args.chart and answer.chart:
                print(textwrap.indent(json.dumps(answer.chart, ensure_ascii=False, indent=2), "  "))
        print("\nResumen:")
        print(textwrap.indent(textwrap.fill(answer.summary, 86), "  "))
        if answer.error:
            print(f"\nError: {answer.error}")


if __name__ == "__main__":
    main()
