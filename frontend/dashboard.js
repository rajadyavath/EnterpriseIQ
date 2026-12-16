"use strict";

const METRICS = [
  ["total_orders", "Orders", "number"], ["completed_orders", "Completed orders", "number"],
  ["booked_order_paise", "Booked order value", "money"], ["collected_paise", "Collected", "money"],
  ["refunded_paise", "Refunded", "money"], ["net_collected_paise", "Net collected", "money"],
  ["on_time_delivery_rate", "On-time delivery", "ratio"], ["low_stock_positions", "Low-stock positions", "number"],
];
const ROUTES = new Set(["auto", "sql", "rag", "hybrid"]);
const UI_ERROR = "The local server could not complete the request. Check that EnterpriseIQ is running and try again.";

function formatMetric(value, kind) {
  if (typeof value !== "number" || !Number.isFinite(value)) return "Not available";
  if (kind === "money") {
    return new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" }).format(value / 100);
  }
  if (kind === "ratio") return new Intl.NumberFormat("en-IN", { style: "percent", maximumFractionDigits: 1 }).format(value);
  return new Intl.NumberFormat("en-IN").format(value);
}

function validDate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || value.startsWith("0000-")) return false;
  const epoch = Date.parse(value + "T00:00:00Z");
  return Number.isFinite(epoch) && new Date(epoch).toISOString().slice(0, 10) === value;
}

function dateQuery(start, end) {
  if ([start, end].some((value) => value && !validDate(value))) {
    throw new Error("Use valid calendar dates.");
  }
  if (start && end && start > end) throw new Error("The start date must be on or before the end date.");
  const query = new URLSearchParams();
  if (start) query.set("start_date", start);
  if (end) query.set("end_date", end);
  return query.size ? "?" + query.toString() : "";
}

function questionPayload(question, route) {
  const text = question.trim();
  if (!text || text.length > 500) throw new Error("Enter a question of 1 to 500 characters.");
  if (!ROUTES.has(route)) throw new Error("Choose a valid data source.");
  return { question: text, route };
}

async function requestJson(url, options = {}, fetcher = fetch) {
  let response;
  try {
    response = await fetcher(url, options);
  } catch {
    throw new Error(UI_ERROR);
  }
  if (!response.ok) {
    if (response.status === 422 || response.status === 400) throw new Error("Please check the request and try again.");
    if (response.status === 429) throw new Error("Too many requests. Try again in a moment.");
    if (response.status === 503) throw new Error("A local dependency is unavailable. Check that the database and, for AI questions, Ollama are running.");
    throw new Error(UI_ERROR);
  }
  try {
    const payload = await response.json();
    if (!payload || typeof payload !== "object" || Array.isArray(payload)) throw new Error();
    return payload;
  } catch {
    throw new Error("The local server returned an unexpected response.");
  }
}

function node(doc, tag, text) {
  const el = doc.createElement(tag);
  if (text !== undefined) el.textContent = String(text);
  return el;
}

function table(doc, label, headings, body) {
  const container = node(doc, "div");
  container.className = "scroller";
  container.tabIndex = 0;
  container.setAttribute("role", "region");
  container.setAttribute("aria-label", label);
  const grid = node(doc, "table");
  const head = node(doc, "thead");
  const tr = node(doc, "tr");
  for (const key of headings) {
    const th = node(doc, "th", key);
    th.scope = "col";
    tr.append(th);
  }
  head.append(tr);
  grid.append(head, body);
  container.append(grid);
  return container;
}

function renderKpis(target, data) {
  const doc = target.ownerDocument;
  target.replaceChildren(...METRICS.map(([key, label, kind]) => {
    const stat = node(doc, "dl");
    stat.className = "stat";
    stat.append(node(doc, "dt", label), node(doc, "dd", formatMetric(data[key], kind)));
    return stat;
  }));
}

function renderAnomalies(target, result) {
  const doc = target.ownerDocument;
  const series = Array.isArray(result.series) ? result.series.filter((item) => item && typeof item === "object") : [];
  if (!series.length) {
    target.replaceChildren(node(doc, "p", "No monthly order series for this period."));
    return;
  }
  const count = (row) => Number.isSafeInteger(row.order_count) && row.order_count >= 0 ? row.order_count : null;
  const max = series.reduce((largest, row) => Math.max(largest, count(row) ?? 0), 1);
  const rows = node(doc, "tbody");
  for (const row of series) {
    const tr = node(doc, "tr");
    const barCell = node(doc, "td");
    barCell.className = "chart";
    if (count(row) !== null) {
      const bar = node(doc, "meter");
      bar.className = "bar";
      bar.max = max;
      bar.value = count(row);
      bar.setAttribute("aria-label", "Monthly order volume");
      barCell.append(bar);
    }
    const signal = row.anomaly === true ? (row.direction === "low" ? "Unusually low" : row.direction === "high" ? "Unusually high" : "Anomaly")
      : row.eligible === true ? "No anomaly" : "Not scored";
    const indicator = node(doc, "td", signal);
    if (row.anomaly === true) indicator.className = "flag";
    tr.append(node(doc, "td", row.month ?? "Unknown"), node(doc, "td", formatMetric(count(row), "number")), barCell, indicator);
    rows.append(tr);
  }
  target.replaceChildren(table(doc, "Monthly order volumes", ["Month", "Orders", "Volume", "Signal"], rows));
}

function details(doc, label, ...children) {
  const element = node(doc, "details");
  element.append(node(doc, "summary", label), ...children);
  return element;
}

function renderAnswer(target, data) {
  const doc = target.ownerDocument;
  const text = typeof data.answer === "string" && data.answer.trim() ? data.answer : "No answer was returned.";
  const prose = node(doc, "p", text);
  prose.className = "prose";
  const items = [prose];
  if (typeof data.route === "string" || typeof data.status === "string") {
    const source = [data.route, data.status].filter((word) => typeof word === "string").join(" / ");
    items.unshift(node(doc, "p", source));
  }
  if (typeof data.sql === "string" && data.sql) items.push(details(doc, data.route === "SQL example" ? "Validated SQL" : "Generated SQL", node(doc, "pre", data.sql)));
  if (Array.isArray(data.columns) && data.columns.length && Array.isArray(data.rows)) {
    const rows = node(doc, "tbody");
    for (const row of data.rows.filter(Array.isArray)) {
      const tr = node(doc, "tr");
      for (let index = 0; index < data.columns.length; index += 1) {
        tr.append(node(doc, "td", row[index] ?? "—"));
      }
      rows.append(tr);
    }
    if (rows.childNodes.length) {
      const grid = table(doc, "SQL result rows", data.columns, rows);
      items.push(details(doc, "Result rows" + (data.truncated === true ? " (limited)" : ""), grid));
    }
  }
  if (Array.isArray(data.evidence)) {
    const sources = node(doc, "ol");
    for (const hit of data.evidence.filter((item) => item && typeof item.text === "string")) {
      const quote = node(doc, "li");
      const label = hit.chunk_id ?? hit.source ?? "Source excerpt";
      quote.append(node(doc, "strong", label), node(doc, "blockquote", hit.text));
      sources.append(quote);
    }
    if (sources.childNodes.length) items.push(details(doc, "Supporting excerpts", sources));
  }
  target.replaceChildren(...items);
}

function mount(doc, fetcher = fetch) {
  const find = (id) => doc.getElementById(id);
  const filters = find("filters");
  const ask = find("ask");
  const metricsStatus = find("metrics-status");
  const askStatus = find("ask-status");
  const kpis = find("kpis");
  const anomalies = find("anomalies");
  const answer = find("answer");
  const status = (el, text, kind = "") => {
    el.textContent = text;
    el.dataset.kind = kind;
  };
  const loading = (form, enabled) => {
    form.querySelector('button[type="submit"]').disabled = enabled;
    form.setAttribute("aria-busy", String(enabled));
  };
  function runOverview() {
    if (filters.getAttribute("aria-busy") === "true") return;
    let query;
    try {
      query = dateQuery(find("start-date").value, find("end-date").value);
    } catch (error) {
      status(metricsStatus, error.message, "error");
      return;
    }
    loading(filters, true);
    status(metricsStatus, "Loading business overview...");
    kpis.replaceChildren();
    anomalies.replaceChildren();
    return Promise.allSettled([
      requestJson("/api/kpis" + query, {}, fetcher),
      requestJson("/api/anomalies" + query, {}, fetcher),
    ]).then(([overview, demand]) => {
      if (overview.status === "fulfilled") renderKpis(kpis, overview.value);
      else kpis.replaceChildren(node(doc, "p", "KPIs unavailable: " + overview.reason.message));
      if (demand.status === "fulfilled") renderAnomalies(anomalies, demand.value);
      else anomalies.replaceChildren(node(doc, "p", "Order volumes unavailable: " + demand.reason.message));
      const partial = overview.status !== "fulfilled" || demand.status !== "fulfilled";
      status(metricsStatus, partial ? "Some business data could not be loaded." : "Business overview updated.", partial ? "error" : "");
    }).finally(() => loading(filters, false));
  }

  filters.addEventListener("submit", (event) => {
    event.preventDefault();
    void runOverview();
  });
  ask.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (ask.getAttribute("aria-busy") === "true") return;
    let payload;
    try {
      payload = questionPayload(find("question").value, find("route").value);
    } catch (error) {
      status(askStatus, error.message, "error");
      return;
    }
    loading(ask, true);
    status(askStatus, "Working on your question...");
    answer.replaceChildren();
    try {
      const result = await requestJson("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }, fetcher);
      renderAnswer(answer, result);
      status(askStatus, "Answer available.");
    } catch (error) {
      status(askStatus, error.message, "error");
    } finally {
      loading(ask, false);
    }
  });
  return runOverview();
}

if (typeof module === "object" && module.exports) {
  module.exports = { dateQuery, formatMetric, mount, questionPayload, renderAnswer, renderAnomalies, requestJson };
} else if (document.body.hasAttribute("data-public-demo")) {
  window.EnterpriseIQ = { renderKpis, renderAnomalies, renderAnswer, requestJson };
} else {
  void mount(document);
}
