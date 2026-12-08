"""Validador de SQL independiente del modelo: solo deja pasar una única consulta SELECT.

Es la primera barrera; la segunda es que la conexión se abre en modo READ ONLY.
"""

from __future__ import annotations

import re


class SQLGuardError(ValueError):
    """La consulta no cumple las reglas de solo lectura."""


FORBIDDEN_KEYWORDS = {
    "insert", "update", "delete", "drop", "alter", "truncate", "create", "grant", "revoke",
    "copy", "merge", "call", "execute", "prepare", "deallocate", "vacuum", "reindex", "lock",
    "refresh", "listen", "notify", "unlisten", "discard", "into",  # into: SELECT ... INTO crea tablas
}

FORBIDDEN_PATTERNS = [
    (re.compile(r"\bpg_\w+", re.I), "catálogos o funciones del sistema (pg_*)"),
    (re.compile(r"\binformation_schema\b", re.I), "information_schema"),
    (re.compile(r"\blo_\w+\s*\(", re.I), "funciones de objetos grandes (lo_*)"),
    (re.compile(r"\bdblink\w*", re.I), "dblink"),
    (re.compile(r"\b(set_config|nextval|setval)\b", re.I), "funciones que modifican estado"),
    (re.compile(r"\b\w*_to_xml\w*\b", re.I), "funciones *_to_xml (ejecutan consultas dinámicas)"),
]

DOLLAR_QUOTE = re.compile(r"\$[A-Za-z_]*\$")


def _strip(sql: str) -> tuple[str, str]:
    """Devuelve (sql sin comentarios, esqueleto sin comentarios ni literales de texto).

    El esqueleto conserva los identificadores entre comillas dobles para que no sirvan
    para esconder nombres prohibidos.
    """
    code: list[str] = []
    skeleton: list[str] = []
    i, n = 0, len(sql)
    while i < n:
        ch, nxt = sql[i], sql[i + 1] if i + 1 < n else ""
        if ch == "-" and nxt == "-":
            end = sql.find("\n", i)
            i = n if end == -1 else end
            code.append(" ")
            skeleton.append(" ")
            continue
        if ch == "/" and nxt == "*":
            end = sql.find("*/", i + 2)
            if end == -1 or "/*" in sql[i + 2:end]:
                raise SQLGuardError("Comentario de bloque sin cerrar o anidado.")
            i = end + 2
            code.append(" ")
            skeleton.append(" ")
            continue
        if ch == "$" and DOLLAR_QUOTE.match(sql, i):
            raise SQLGuardError("No se permiten literales con $$.")
        if ch in ("'", '"'):
            j = i + 1
            while True:
                k = sql.find(ch, j)
                if k == -1:
                    raise SQLGuardError("Comillas sin cerrar.")
                if k + 1 < n and sql[k + 1] == ch:  # comilla duplicada = escapada
                    j = k + 2
                    continue
                break
            token = sql[i:k + 1]
            if "\\" in token:  # evita ambigüedades con E'...' y U&'...'
                raise SQLGuardError("No se permiten barras invertidas en literales o identificadores.")
            code.append(token)
            skeleton.append(" '' " if ch == "'" else f" {token} ")
            i = k + 1
            continue
        code.append(ch)
        skeleton.append(ch)
        i += 1
    return "".join(code), "".join(skeleton)


def validate_select(sql: str) -> str:
    """Valida y devuelve la consulta limpia (sin comentarios ni ';' final). Lanza SQLGuardError."""
    if not sql or not sql.strip():
        raise SQLGuardError("La consulta está vacía.")

    code, skeleton = _strip(sql)
    code, skeleton = code.strip(), skeleton.strip()
    while code.endswith(";"):
        code = code[:-1].rstrip()
    while skeleton.endswith(";"):
        skeleton = skeleton[:-1].rstrip()

    if ";" in skeleton:
        raise SQLGuardError("Solo se permite una sentencia.")

    first = re.match(r"[\s(]*([A-Za-z]+)", skeleton)
    if not first or first.group(1).lower() not in ("select", "with"):
        raise SQLGuardError("Solo se permiten consultas SELECT.")

    words = set(re.findall(r"[a-z_][a-z0-9_$]*", skeleton.lower()))
    found = sorted(words & FORBIDDEN_KEYWORDS)
    if found:
        raise SQLGuardError(f"Palabra no permitida: {', '.join(w.upper() for w in found)}.")

    for pattern, label in FORBIDDEN_PATTERNS:
        if pattern.search(skeleton):
            raise SQLGuardError(f"No se permite usar {label}.")

    return code
