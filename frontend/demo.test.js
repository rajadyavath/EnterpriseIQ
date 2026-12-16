"use strict";
const assert = require("node:assert/strict");
const { test } = require("node:test");
const { startDemo } = require("./demo.js");

function fixture() {
  const ids = Object.fromEntries(["demo-status", "period", "question-example", "kpis", "anomalies", "answer"]
    .map(id => [id, { disabled: true, events: {}, addEventListener(name, fn) { this.events[name] = fn; } }]));
  ids.period.value = "all";
  ids["question-example"].value = "returns";
  return { ids, doc: { getElementById: id => ids[id] } };
}
test("public dashboard switches actual payloads without sending questions", async () => {
  const { ids, doc } = fixture();
  const report = total_orders => ({ kpis: { total_orders }, anomalies: {} });
  const answers = [];
  const renderers = {
    requestJson: async url => {
      assert.equal(url, "./demo-data.json");
      return { reports: { all: report(15000), "2024": report(7500) },
        questions: { returns: "policy", sql: "fixed query" } };
    },
    renderKpis: (node, data) => { node.orders = data.total_orders; },
    renderAnomalies: () => {},
    renderAnswer: (node, answer) => answers.push(answer),
  };
  await startDemo(doc, renderers);
  assert.equal(ids.kpis.orders, 15000);
  ids.period.value = "2024";
  ids.period.events.change();
  assert.equal(ids.kpis.orders, 7500);
  ids.period.value = "__proto__";
  ids.period.events.change();
  assert.equal(ids.kpis.orders, 7500);
  ids["question-example"].value = "sql";
  ids["question-example"].events.change();
  assert.deepEqual(answers, ["policy", "fixed query"]);
  assert.equal(ids.period.disabled, false);
});
test("failed demo loads leave controls disabled", async () => {
  const { ids, doc } = fixture();
  await startDemo(doc, { requestJson: async () => { throw new Error("internal path"); } });
  assert.equal(ids.period.disabled, true);
  assert.match(ids["demo-status"].textContent, /try refreshing/i);
  assert.doesNotMatch(ids["demo-status"].textContent, /internal path/);
});
