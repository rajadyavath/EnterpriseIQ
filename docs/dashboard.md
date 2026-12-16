# Local EnterpriseIQ dashboard

Open http://127.0.0.1:8000/dashboard/ while EnterpriseIQ's FastAPI backend
is running. Use the trailing slash so relative assets resolve correctly.
The dashboard is served by the backend and requires no npm dependencies,
CDN, separate frontend server or credentials for the local demo. Do not
expose the unauthenticated demo on a public network as-is.

- Set either or both inclusive order dates and select **Apply dates**.
  KPI amounts are returned as integer paise and shown as INR; rates and
  absent data are not confused with zero. Inventory is a current snapshot.
- Review the monthly orders chart and anomaly labels. The chart's bars
  scale to the largest month in the displayed results; order counts are
  shown alongside. A month may be unscored.
- Enter a question, select a route, and press **Ask**. Include date
  constraints in the wording if relevant; overview filters are separate.
  SQL, result rows and policy excerpts expand when supplied by the API.
  A question that cannot be answered can return an abstention.

API outputs are rendered as literal text instead of HTML. The prompt is
submitted only on form submission to EnterpriseIQ, not to an external
endpoint. Backend query limits and timeouts still govern execution.

Verify client behavior (no server or dependencies required):

```powershell
node --test frontend/dashboard.test.js
```

The tests cover request serialization, dates, loading, duplicate submission,
partial failures and safe rendering. For a full-stack smoke test, load
the generated database, start the backend, open the dashboard, verify two
different date ranges, then ask one SQL question and one existing policy query.
Live answers depend on the configured Ollama model for the routes that use it.
