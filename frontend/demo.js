"use strict";

async function startDemo(doc, renderers, fetcher) {
  const find = (id) => doc.getElementById(id);
  const status = find("demo-status");
  const period = find("period");
  const example = find("question-example");
  try {
    const data = await renderers.requestJson("./demo-data.json", {}, fetcher);
    const renderOverview = () => {
      const report = Object.hasOwn(data.reports, period.value) && data.reports[period.value];
      if (!report) return;
      renderers.renderKpis(find("kpis"), report.kpis);
      renderers.renderAnomalies(find("anomalies"), report.anomalies);
    };
    const renderExample = () => {
      const answer = Object.hasOwn(data.questions, example.value) && data.questions[example.value];
      if (answer) renderers.renderAnswer(find("answer"), answer);
    };
    renderOverview();
    renderExample();
    period.addEventListener("change", renderOverview);
    example.addEventListener("change", renderExample);
    period.disabled = false;
    example.disabled = false;
    status.textContent = "Synthetic snapshot loaded.";
  } catch {
    status.textContent = "The public demo data could not be loaded. Try refreshing the page.";
  }
}

if (typeof module === "object" && module.exports) module.exports = { startDemo };
else void startDemo(document, window.EnterpriseIQ, fetch);
