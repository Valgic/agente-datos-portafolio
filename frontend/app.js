"use strict";

const $ = (selector) => document.querySelector(selector);
const SERIES_VARS = ["--series-1", "--series-2", "--series-3", "--series-4",
                     "--series-5", "--series-6", "--series-7", "--series-8"];

const numberFmt = new Intl.NumberFormat("es-MX", { maximumFractionDigits: 2 });
const moneyFmt = new Intl.NumberFormat("es-MX", { style: "currency", currency: "MXN", maximumFractionDigits: 2 });
const compactMoneyFmt = new Intl.NumberFormat("es-MX", { style: "currency", currency: "MXN", notation: "compact",
                                                         maximumFractionDigits: 1 });

const PERCENT_RE = /(pct|porcentaje|margen|participaci|tasa|proporci)/i;
const MONEY_RE = /(ingreso|venta|total|utilidad|costo|monto|precio|ticket|gasto|importe|ganancia)/i;
const ID_RE = /(^id_|_id$|^id$|posicion|ranking|^anio$|^año$)/i;

let chart = null;
let lastAnswer = null;

// ---------- Formato de valores ----------

function kindOf(column) {
  if (ID_RE.test(column)) return "plain";
  if (PERCENT_RE.test(column)) return "percent";
  if (MONEY_RE.test(column)) return "money";
  return "number";
}

function formatValue(column, value, compact = false) {
  if (value === null || value === undefined) return "—";
  if (typeof value !== "number") return String(value);
  switch (kindOf(column)) {
    case "plain": return String(value);
    case "percent": return `${numberFmt.format(value)} %`;
    case "money": return compact ? compactMoneyFmt.format(value) : moneyFmt.format(value);
    default: return numberFmt.format(value);
  }
}

// ---------- Utilidades de DOM ----------

function el(tag, attrs = {}, text) {
  const node = document.createElement(tag);
  Object.entries(attrs).forEach(([k, v]) => node.setAttribute(k, v));
  if (text !== undefined) node.textContent = text;
  return node;
}

function cssVar(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

// ---------- Tabla ----------

function renderTable(columns, rows) {
  const numeric = columns.map((_, i) => rows.some((r) => typeof r[i] === "number"));
  const table = el("table");
  const headRow = el("tr");
  columns.forEach((c, i) => headRow.append(el("th", { scope: "col", class: numeric[i] ? "num" : "" }, c)));
  const head = el("thead");
  head.append(headRow);
  table.append(head);
  const body = el("tbody");
  rows.forEach((row) => {
    const tr = el("tr");
    row.forEach((v, i) => tr.append(el("td", { class: numeric[i] ? "num" : "" }, formatValue(columns[i], v))));
    body.append(tr);
  });
  table.append(body);
  return table;
}

// ---------- Gráfico ----------

function styleChart(config) {
  const cfg = structuredClone(config);
  const colors = SERIES_VARS.map(cssVar);
  const surface = cssVar("--surface-1");
  const ink = cssVar("--text-secondary");
  const grid = cssVar("--grid");
  const datasets = cfg.data.datasets;
  const labels = cfg.data.labels;

  Chart.defaults.color = ink;
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;

  const tooltip = {
    callbacks: {
      label: (ctx) => {
        const raw = ctx.raw;
        const name = cfg.type === "pie" ? ctx.label : ctx.dataset.label;
        return ` ${name}: ${formatValue(ctx.dataset.label, raw)}`;
      },
    },
  };
  cfg.options = cfg.options || {};
  cfg.options.maintainAspectRatio = false;
  cfg.options.plugins = { ...(cfg.options.plugins || {}), tooltip };
  cfg.options.plugins.title = { ...(cfg.options.plugins.title || {}), color: cssVar("--text-primary"),
                                font: { size: 14, weight: "600" }, padding: { bottom: 16 } };
  cfg.options.plugins.legend = { ...(cfg.options.plugins.legend || {}),
                                 labels: { usePointStyle: true, boxWidth: 8, boxHeight: 8 } };

  if (cfg.type === "pie") {
    const ds = datasets[0];
    ds.backgroundColor = labels.map((_, i) => colors[i]);  // el backend limita a 8 porciones
    ds.borderColor = surface;
    ds.borderWidth = 2;
    cfg.options.plugins.legend.position = "right";
    return cfg;
  }

  // Barras horizontales cuando hay muchas categorías o etiquetas largas (rankings de clientes, etc.).
  const horizontal = cfg.type === "bar" &&
    (labels.length > 10 || Math.max(...labels.map((l) => String(l).length)) > 14);
  const valueAxis = horizontal ? "x" : "y";
  const categoryAxis = horizontal ? "y" : "x";

  datasets.forEach((ds, i) => {
    const color = colors[i];
    if (cfg.type === "line") {
      Object.assign(ds, { borderColor: color, backgroundColor: color, borderWidth: 2, pointRadius: 4,
                          pointHoverRadius: 6, pointBackgroundColor: color, pointBorderColor: surface,
                          pointBorderWidth: 2 });
    } else {
      Object.assign(ds, { backgroundColor: color, borderRadius: 4, borderSkipped: "start", maxBarThickness: 44 });
    }
  });

  const firstLabel = datasets[0]?.label || "";
  cfg.options.indexAxis = horizontal ? "y" : "x";
  cfg.options.interaction = { mode: "index", intersect: false, axis: horizontal ? "y" : "x" };
  cfg.options.scales = {
    [valueAxis]: {
      beginAtZero: true,
      grid: { color: grid },
      border: { display: false },
      ticks: { callback: (v) => formatValue(firstLabel, v, true) },
    },
    [categoryAxis]: { grid: { display: false }, border: { color: grid } },
  };
  return cfg;
}

function renderChart(answer) {
  if (chart) { chart.destroy(); chart = null; }
  const wrap = $("#chart-wrap");
  const config = answer.chart;
  const drawable = config && config.type !== "table" && window.Chart &&
                   config.data.datasets.length <= SERIES_VARS.length;
  wrap.hidden = !drawable;
  if (!drawable) return false;

  const styled = styleChart(config);
  const canvas = $("#chart");
  canvas.setAttribute("aria-label", styled.options?.plugins?.title?.text || "Gráfico de resultados");
  chart = new Chart(canvas, styled);
  return true;
}

// ---------- Respuesta ----------

const STATUS_STYLE = {
  ok: "", sin_resultados: "info", no_respondible: "info", fuera_de_alcance: "info", error: "error",
};

function renderAnswer(answer) {
  lastAnswer = answer;
  $("#answer").hidden = false;
  $("#answer-question").textContent = answer.question;

  const message = $("#answer-message");
  message.className = `message ${STATUS_STYLE[answer.status] ?? ""}`;
  message.textContent = answer.summary || "";
  if (answer.error && answer.error !== answer.summary) {
    message.append(el("span", { class: "detail" }, answer.error));
  }

  const charted = renderChart(answer.status === "ok" ? answer : { chart: null });

  const hasRows = answer.rows && answer.rows.length > 0;
  const dataPanel = $("#data-panel");
  dataPanel.hidden = !hasRows;
  if (hasRows) {
    $("#table-wrap").replaceChildren(renderTable(answer.columns, answer.rows));
    $("#data-count").textContent = `(${answer.rows.length} filas${answer.truncated ? ", truncado a 500" : ""})`;
    dataPanel.open = !charted;  // si no hay gráfico, la tabla es la visualización
  }

  const sqlPanel = $("#sql-panel");
  sqlPanel.hidden = !(answer.sql || answer.trace?.length);
  $("#sql-explanation").textContent = answer.explanation || "";
  $("#sql-code").textContent = answer.sql || "(no se generó SQL)";
  $("#trace").replaceChildren(...(answer.trace || []).map((t) => el("li", {}, t)));
}

function renderError(question, text) {
  renderAnswer({ question, status: "error", summary: text, rows: [], trace: [] });
}

// ---------- Interacción ----------

async function ask(question) {
  question = question.trim();
  if (!question) return;
  const button = $("#ask-button");
  button.disabled = true;
  // La URL refleja la pregunta para poder compartirla: /?q=...
  history.replaceState(null, "", `?q=${encodeURIComponent(question)}`);
  $("#result").hidden = false;
  $("#loading").hidden = false;
  $("#answer").hidden = true;

  try {
    const response = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      const detail = typeof body.detail === "string" ? body.detail : `Error ${response.status}`;
      renderError(question, detail);
    } else {
      renderAnswer(await response.json());
    }
  } catch {
    renderError(question, "No se pudo contactar al servidor.");
  } finally {
    $("#loading").hidden = true;
    button.disabled = false;
  }
}

async function loadStatus() {
  const dot = $("#status-dot");
  const text = $("#status-text");
  try {
    const health = await (await fetch("/api/health")).json();
    dot.className = `dot ${health.database === "ok" ? "ok" : "bad"}`;
    text.textContent = health.database === "ok" ? `Modelo: ${health.model}` : "Base de datos no disponible";
  } catch {
    dot.className = "dot bad";
    text.textContent = "Servidor no disponible";
  }
}

async function loadExamples() {
  try {
    const examples = await (await fetch("/api/examples")).json();
    $("#examples").replaceChildren(...examples.map((q) => {
      const b = el("button", { type: "button" }, q);
      b.addEventListener("click", () => { $("#question").value = q; ask(q); });
      return b;
    }));
  } catch { /* los ejemplos son opcionales */ }
}

$("#ask-form").addEventListener("submit", (event) => {
  event.preventDefault();
  ask($("#question").value);
});

// Redibuja con los colores del tema si el sistema cambia entre claro y oscuro.
window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
  if (lastAnswer?.status === "ok") renderChart(lastAnswer);
});

loadStatus();
loadExamples();

const sharedQuestion = new URLSearchParams(location.search).get("q");
if (sharedQuestion) {
  $("#question").value = sharedQuestion;
  ask(sharedQuestion);
}
