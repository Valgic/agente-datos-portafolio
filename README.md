# Pregúntale a tus datos

[![CI](https://github.com/Valgic/agente-datos-portafolio/actions/workflows/ci.yml/badge.svg)](https://github.com/Valgic/agente-datos-portafolio/actions/workflows/ci.yml)

Sistema multi-agente que responde preguntas en español sobre una base de datos de ventas: convierte la pregunta en SQL, la ejecuta de forma segura en PostgreSQL y devuelve un gráfico con un resumen del hallazgo principal.

![Captura: pregunta sobre ingresos y margen por categoría, con gráfico de barras y resumen](docs/screenshot.png)

> *"¿Qué categoría de producto generó más ingresos y cuál tuvo mejor margen?"* → SQL con JOIN y agregaciones → gráfico de barras → *"Electrónica generó más ingresos con $23.9M, aunque su margen de 17.3% es el más bajo…"*

## Arquitectura

```mermaid
flowchart LR
    U[Usuario] -->|pregunta| FE[Frontend<br/>HTML + JS + Chart.js]
    FE -->|POST /api/ask| API[FastAPI]
    API --> O{Orquestador}
    O -->|fuera de alcance| R[Respuesta directa]
    O -->|pregunta de datos| S[Agente SQL]
    S -->|SQL| G[Validador<br/>solo SELECT]
    G --> DB[(PostgreSQL<br/>transacción READ ONLY)]
    DB -->|error| S
    DB -->|filas| V[Agente de visualización]
    V -->|tipo de gráfico + resumen| B[Constructor de<br/>config Chart.js]
    B --> API
```

| Componente | Responsabilidad |
|---|---|
| **Orquestador** | Clasifica la pregunta, decide qué agentes llamar y en qué orden, y maneja errores: si el SQL falla, reintenta una vez pasándole al agente SQL el error real de PostgreSQL. |
| **Agente SQL** | Lee el esquema real de la base (columnas, relaciones, valores de ejemplo, rango de fechas) y genera una consulta para PostgreSQL. |
| **Agente de visualización** | Elige entre barras, línea, pastel o tabla, y redacta un resumen de 2–3 frases con cifras concretas. |

## Decisiones de diseño

- **Dos barreras de seguridad independientes del modelo.** El SQL generado pasa por un [validador propio](app/agents/sql_guard.py) (una sola sentencia `SELECT`/`WITH`, sin `INSERT`/`UPDATE`/`DELETE`/`DROP`…, sin `SELECT INTO`, sin funciones de sistema `pg_*`, sin trucos con comillas o comentarios) **y** se ejecuta en una transacción `READ ONLY` con `statement_timeout` y tope de 500 filas. Aunque el modelo se equivoque o reciba una inyección de prompt, la base no se puede modificar. Ambas capas están cubiertas por tests.
- **Los números del gráfico nunca pasan por el modelo.** Claude solo decide *qué* graficar (tipo y columnas); el JSON de Chart.js se [construye en código](app/agents/viz_agent.py) con los valores reales. Si la elección no encaja con los datos (columna inexistente, magnitudes incomparables en el mismo eje, pastel con demasiadas porciones) se corrige o se cae a tabla.
- **Salidas estructuradas.** Cada agente responde con un esquema Pydantic validado (structured outputs de la API de Claude), no con texto libre que haya que interpretar.
- **El reintento usa el error real.** Si PostgreSQL rechaza la consulta, el agente SQL recibe su consulta anterior y el mensaje exacto del error para corregirla.
- **Modelo configurable.** `CLAUDE_MODEL` en `.env`. Por defecto se usa Claude Haiku 5.5: con este esquema responde bien a las preguntas de prueba en ~8–14 s con un costo por pregunta mucho menor que un modelo grande.

## Stack

**Backend:** Python 3.11+, FastAPI, SDK oficial `anthropic`, Pydantic, psycopg2 · **Base de datos:** PostgreSQL 16 · **Frontend:** HTML, CSS y JavaScript sin frameworks, Chart.js · **Infraestructura:** Docker Compose, GitHub Actions · **Calidad:** pytest, ruff

## Cómo ejecutarlo

Requisitos: Docker y una API key de Claude ([console.anthropic.com](https://console.anthropic.com)).

```bash
git clone https://github.com/Valgic/agente-datos-portafolio.git
cd agente-datos-portafolio
cp .env.example .env            # y rellena ANTHROPIC_API_KEY
docker compose up -d --build
docker compose exec app python scripts/seed_data.py   # carga 12 meses de ventas sintéticas
```

Abre **http://localhost:8000**. Adminer (explorador de la base) queda en http://localhost:8080.

<details>
<summary>Sin Docker para la app (desarrollo local)</summary>

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows  (Linux/macOS: source .venv/bin/activate)
pip install -r requirements-dev.txt
docker compose up -d db         # solo PostgreSQL
python scripts/seed_data.py
uvicorn app.main:app --reload
```

Demo por consola: `python scripts/ask_demo.py ["tu pregunta"] [--chart]`
</details>

## API

| Método | Ruta | Descripción |
|---|---|---|
| `POST` | `/api/ask` | `{"question": "..."}` → estado, resumen, SQL, filas, config de Chart.js y traza de los agentes |
| `GET` | `/api/health` | Modelo en uso y estado de la base |
| `GET` | `/api/examples` | Preguntas de ejemplo |
| `GET` | `/docs` | Documentación interactiva (OpenAPI) |

Las respuestas se pueden compartir por URL: `http://localhost:8000/?q=¿Qué canal vende más?`

## Tests

```bash
pytest                          # unitarios (no llaman a Claude ni a la base)
RUN_DB_TESTS=1 pytest           # + integración contra PostgreSQL con datos cargados
```

- **Validador SQL:** más de 20 consultas maliciosas (escrituras ocultas en CTE, `; DROP`, `pg_sleep`, comillas y comentarios engañosos…).
- **Orquestador:** reintento con el error, abandono tras un reintento, degradación a tabla si falla la visualización.
- **Integración:** la conexión rechaza escrituras aunque se salte el validador, el tope de 500 filas, y el flujo completo corrigiendo un error real de PostgreSQL (con Claude simulado).

El CI ejecuta lint y todos los tests en Python 3.11 y 3.12 contra un PostgreSQL 16 real, y construye la imagen Docker.

## Estructura

```
app/
  main.py              API FastAPI + servidor del frontend
  agents/
    orchestrator.py    flujo entre agentes y manejo de errores
    sql_agent.py       pregunta → SQL → filas
    sql_guard.py       validador de solo lectura
    viz_agent.py       filas → config de Chart.js + resumen
    prompts/           prompts de sistema de cada agente
  db.py                conexión READ ONLY, límites y lectura del esquema
  llm.py               cliente de Claude con salidas estructuradas y manejo de errores
frontend/              index.html, app.js, styles.css
scripts/               generador de datos sintéticos y demo por consola
tests/
```

## Datos

Los datos son **sintéticos** ([`scripts/seed_data.py`](scripts/seed_data.py)), reproducibles con una semilla fija: 300 clientes, 25 productos en 5 categorías y 6,000 ventas de 12 meses, con estacionalidad (Buen Fin y diciembre), descuentos y clientes corporativos de mayor volumen.

## Próximos pasos

- Frontend en React + TypeScript
- Progreso en tiempo real de cada agente (Server-Sent Events)
- Historial de preguntas persistido y preguntas de seguimiento con contexto
- Conjunto de evaluación con comparación de precisión, costo y latencia entre modelos
- Demo pública con límite de peticiones
