# Pregúntale a tus datos — reglas del proyecto

Sistema multi-agente de portafolio: el usuario hace una pregunta en lenguaje natural sobre datos de ventas y recibe una respuesta, un gráfico y un resumen.

## Stack
- Python 3.11+ (venv en `.venv/`), FastAPI + uvicorn.
- Claude API con el SDK oficial `anthropic` (nunca HTTP crudo ni shims compatibles con OpenAI).
  - Modelo por defecto: `claude-opus-5-5`, configurable con la variable `CLAUDE_MODEL`.
  - Leer `stop_reason` antes de usar `content`; manejar `refusal`.
  - Sin prefill de asistente; para salidas JSON usar structured outputs (`output_config.format`) o tools con `strict: true`.
- PostgreSQL 16 vía `psycopg2-binary`. Credenciales solo desde `.env` con `python-dotenv`.
- Frontend: HTML + JS plano + Chart.js (CDN). Sin frameworks ni build step.

## Arquitectura
- **Orquestador**: recibe la pregunta, decide qué agentes invocar y en qué orden, compone la respuesta final.
- **Agente SQL**: genera SQL a partir de la pregunta y el esquema, lo valida y lo ejecuta. **Solo SELECT.**
- **Agente de visualización**: recibe filas + pregunta, devuelve una especificación de gráfico para Chart.js y un resumen en texto.
- Los agentes se comunican con estructuras tipadas (dataclasses/Pydantic), no con texto libre.

## Reglas de seguridad (obligatorias)
1. El agente SQL solo ejecuta sentencias `SELECT` (o `WITH ... SELECT`). Rechazar cualquier otra cosa antes de ejecutar: una sola sentencia, sin `;` intermedios, sin INSERT/UPDATE/DELETE/DROP/ALTER/CREATE/TRUNCATE/GRANT/COPY, etc.
2. Ejecutar consultas en una transacción de solo lectura (`SET TRANSACTION READ ONLY`) con `statement_timeout` y un `LIMIT` máximo de filas.
3. Idealmente usar un rol de PostgreSQL con permisos solo de lectura para el agente.
4. Nunca escribir secretos en código, logs ni commits. `.env` está en `.gitignore`.

## Restricciones del entorno
- **No modificar** `.env` ni `.gitignore` sin pedirlo. En `docker-compose.yml` no tocar los servicios `db` ni `adminer` (el servicio `app` sí es del proyecto).
- En Docker también corren `odoo18_web` y `odoo18_db`: **no tocarlos ni conectarse a ellos**. La base del proyecto es `agente_datos_db` en `localhost:5432` (Odoo está en otro puerto).

## Convenciones
- Código e identificadores en inglés; textos de UI, prompts y documentación en español.
- Módulos pequeños, funciones con type hints.
- Comandos:
  - Cargar datos (borra y recrea las tablas): `.venv\Scripts\python scripts\seed_data.py`
  - Demo por consola: `.venv\Scripts\python scripts\ask_demo.py [--chart] ["pregunta"]`
  - Todo con Docker: `docker compose up -d --build` y luego `docker compose exec app python scripts/seed_data.py`
  - Lint: `.venv\Scripts\python -m ruff check .`
  - Tests: `.venv\Scripts\python -m pytest` (añade `RUN_DB_TESTS=1` para los de integración con PostgreSQL)
  - `seed_data.py` es determinista: no cambies el orden de las llamadas a `rng` o cambiarán todos los datos.
  - Servidor + frontend: `.venv\Scripts\python -m uvicorn app.main:app --reload` → http://localhost:8000
- API: `POST /api/ask {"question": "..."}`, `GET /api/health`, `GET /api/examples`; docs en `/docs`. El frontend (`frontend/`) se sirve en `/` y `/static`.
- Modelo actual en `.env`: `CLAUDE_MODEL=claude-haiku-5-5` (el código usa `claude-opus-5-5` si falta la variable).
- Variables opcionales en `.env`: `CLAUDE_MODEL`, `SQL_MAX_ROWS` (tope 500), `SQL_TIMEOUT_MS`, `SQL_AGENT_DB_USER`/`SQL_AGENT_DB_PASSWORD` (rol de solo lectura).
- Prompts de los agentes en `app/agents/prompts/*.md`. El JSON de Chart.js lo arma el código (`viz_agent.build_chart`); el modelo solo elige tipo y columnas.
