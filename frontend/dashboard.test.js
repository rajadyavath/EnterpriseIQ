"use strict";

const assert = require("node:assert/strict");
const { test } = require("node:test");
const { dateQuery, formatMetric, mount, questionPayload, renderAnswer, requestJson } = require("./dashboard.js");

class Element {
  constructor(doc, tag) {
    this.ownerDocument = doc;
    this.tagName = tag;
    this.dataset = {};
    this.childNodes = [];
    this.value = "";
    this.textContent = "";
    this.attributes = {};
    this.listeners = {};
    this.disabled = false;
  }
  append(...children) { this.childNodes.push(...children); }
  replaceChildren(...children) { this.childNodes = children; }
  setAttribute(key, value) { this.attributes[key] = value; }
  getAttribute(key) { return this.attributes[key]; }
  querySelector() { return this.submit; }
  addEventListener(name, fn) { this.listeners[name] = fn; }
  submitForm() { return this.listeners.submit({ preventDefault() {} }); }
  flatten() { return [this, ...this.childNodes.flatMap((child) => child.flatten())]; }
}

function fixture() {
  const ids = new Map();
  const doc = {
    createElement: (tag) => new Element(doc, tag),
    getElementById: (id) => ids.get(id),
  };
  for (const id of ["kpis", "anomalies", "metrics-status", "ask-status", "answer", "start-date", "end-date", "question", "route"]) {
    ids.set(id, doc.createElement("div"));
  }
  for (const id of ["ask", "filters"]) {
    const form = doc.createElement("form");
    form.submit = doc.createElement("button");
    ids.set(id, form);
  }
  return { doc, ids };
}

const ok = (value) => ({ ok: true, json: async () => value });
const failed = (status) => ({ ok: false, status });

test("serializes inclusive single-ended and closed periods, rejects reversed and malformed periods", () => {
  assert.equal(dateQuery("", ""), "");
  assert.equal(dateQuery("", "2025-03-01"), "?end_date=2025-03-01");
  assert.equal(dateQuery("2025-02-01", "2025-03-01"), "?start_date=2025-02-01&end_date=2025-03-01");
  assert.throws(() => dateQuery("2025-03-02", "2025-03-01"), /on or before/);
  assert.throws(() => dateQuery("2025-0x-01", ""), /valid/);
  assert.throws(() => dateQuery("2025-02-29", ""), /valid/);
  assert.equal(dateQuery("2024-02-29", ""), "?start_date=2024-02-29");
});

test("formats paise, fractions, zero, and missing values without claiming missing metrics are zero", () => {
  assert.equal(formatMetric(12345, "money"), "₹123.45");
  assert.equal(formatMetric(0.925, "ratio"), "92.5%");
  assert.equal(formatMetric(0, "number"), "0");
  assert.equal(formatMetric(null, "ratio"), "Not available");
});

test("accepts trimmed question and route; rejects blanks, oversize, and unsupported routes", () => {
  assert.deepEqual(questionPayload(" Which region?  ", "sql"), { question: "Which region?", route: "sql" });
  assert.throws(() => questionPayload("  ", "auto"), /1 to 500/);
  assert.throws(() => questionPayload("a".repeat(501), "auto"), /1 to 500/);
  assert.throws(() => questionPayload("valid", "bad"), /valid data source/);
});

test("HTTP failures and malformed responses become actionable bounded messages", async () => {
  await assert.rejects(requestJson("/mock", {}, async () => failed(503)), /Ollama/);
  await assert.rejects(requestJson("/mock", {}, async () => ok([])), /unexpected response/);
  await assert.rejects(requestJson("/mock", {}, async () => { throw new Error("private detail"); }), (error) =>
    !error.message.includes("private detail") && error.message.includes("local server"));
});

test("untrusted provenance, SQL, and cells are rendered only as literal text", () => {
  const { ids } = fixture();
  const answer = ids.get("answer");
  const escaped = "<img src=x onerror=alert(1)>";
  renderAnswer(answer, { answer: escaped, columns: [escaped], rows: [[escaped]],
    sql: escaped, evidence: [{ source: escaped, text: escaped }] });
  const elements = answer.flatten();
  assert.equal(elements.filter((el) => el.textContent === escaped).length, 6);
  assert.ok(!elements.some((el) => ["img", "iframe", "script"].includes(el.tagName)));
  renderAnswer(answer, {});
  assert.equal(answer.childNodes[0].textContent, "No answer was returned.");
});

test("dashboard shows successful KPI data alongside an anomaly error and submits a question", async () => {
  const { doc, ids } = fixture();
  const calls = [];
  let failVolume = true;
  const fetchStub = async (url, options = {}) => {
    calls.push([url, options]);
    if (url.startsWith("/api/kpis")) return ok({ total_orders: 18 });
    if (url.startsWith("/api/anomalies")) return failVolume ? failed(500)
      : ok({ series: [{ month: "2025-02", order_count: 1, eligible: true, anomaly: true, direction: "low" }] });
    return ok({ answer: "There are 18 orders.", status: "ok", route: "sql" });
  };
  await mount(doc, fetchStub);
  assert.ok(ids.get("kpis").flatten().some((el) => el.textContent === "18"));
  assert.match(ids.get("anomalies").childNodes[0].textContent, /unavailable/);
  assert.equal(ids.get("metrics-status").dataset.kind, "error");

  failVolume = false;
  ids.get("start-date").value = "2025-02-01";
  ids.get("filters").submitForm();
  await new Promise(setImmediate);
  assert.ok(calls.some(([url]) => url === "/api/anomalies?start_date=2025-02-01"));
  assert.ok(ids.get("anomalies").flatten().some((el) => el.textContent === "Unusually low"));
  assert.equal(ids.get("metrics-status").dataset.kind, "");

  ids.get("question").value = "How many orders?";
  ids.get("route").value = "sql";
  await ids.get("ask").submitForm();
  const [url, options] = calls.at(-1);
  assert.equal(url, "/api/ask");
  assert.equal(options.method, "POST");
  assert.deepEqual(JSON.parse(options.body), { question: "How many orders?", route: "sql" });
  assert.ok(ids.get("answer").flatten().some((el) => el.textContent === "There are 18 orders."));
  assert.equal(ids.get("ask").submit.disabled, false);
});

test("question has no duplicate in-flight requests and retains accessible errors", async () => {
  const { doc, ids } = fixture();
  let requests = 0;
  let complete;
  const fetchStub = async (url) => {
    if (url !== "/api/ask") return ok({});
    requests += 1;
    return new Promise((resolve) => { complete = resolve; });
  };
  await mount(doc, fetchStub);
  ids.get("question").value = "";
  ids.get("route").value = "sql";
  await ids.get("ask").submitForm();
  assert.equal(requests, 0);
  ids.get("question").value = "Which region?";
  const first = ids.get("ask").submitForm();
  assert.equal(ids.get("ask").submit.disabled, true);
  await ids.get("ask").submitForm();
  assert.equal(requests, 1);
  complete(failed(503));
  await first;
  assert.equal(ids.get("ask").submit.disabled, false);
  assert.match(ids.get("ask-status").textContent, /local dependency/);
});
