# Private production-hardening checkpoints

These checkpoints cover recovery and authenticated loopback staging. The public
site remains static. This is not a production deployment: do not expose the
FastAPI application to a network.

## 1. SQLite backup and restore rehearsal

Use an empty, private destination directory on a local filesystem supporting hard
links. Files and directories must be accessible only to the service owner.
Run from the repository root:

```sh
python -m src.database.recovery backup /private/current.db /private/recovery/backup.db
python -m src.database.recovery restore /private/recovery/backup.db /private/recovery/restore-check.db
python -m unittest discover -s tests -p test_recovery_unittest.py -v
python -m scripts.recovery_drill
python -m scripts.recovery_drill --api
```

The backup is a consistent SQLite snapshot including committed WAL data. Existing
destinations are never replaced. Run the read-only verification against a fresh
restore path before considering a controlled cutover. The synthetic drill verifies
all table counts and KPI fields before and after restore. With `--api`, it also
starts fresh FastAPI application interpreters and compares JSON KPI responses. The command checks SQLite integrity, foreign keys, and an
expected table marker; it is not a full schema migration validator.

The business database is the only recovery target in this checkpoint. It does
not protect the separate replay journal, policy documents, model artifacts,
configuration, or identity state. No scheduled backup, remote encrypted copy,
retention policy, concurrent writer stress test, crash/power-loss guarantee, or
production recovery target (RPO/RTO) is claimed.

## Gates before network exposure

1. Require a supported identity provider through a private/authenticated ingress
   with private service binding, TLS, safe configuration, and explicit role checks.
   Test denial of anonymous and wrong-role access at the deployed boundary.
2. Define trusted tenant identity, isolate business data and RAG indexes/exports,
   and verify that tenant-specific data cannot cross boundaries. Until then,
   support only isolated single-tenant instances with synthetic data.
3. Add ready/live distinction, request size/time bounds, workload limits and
   rate limits, secret handling, and logs/alerts that do not expose prompts or data.
4. Protect all state with encrypted, access-controlled, retained off-host backups.
   Automate independent restore verification with measured recovery time and data loss.
5. Run representative load, dependency outage, rollback, and operational incident
   drills in a private staging environment before considering deployment.

## 2. Authenticated private staging

`local_demo` is the existing unauthenticated, loopback-only development profile.
Select `private_staging` explicitly to require HTTP Basic credentials for every
path, including health and dashboard assets. API documentation endpoints are
disabled. A missing/invalid credential configuration or unknown profile prevents
startup, and requests from non-loopback ASGI peers are denied.

Set `API_ACCESS_PROFILE=private_staging`, `STAGING_USERNAME`, and
`STAGING_PASSWORD` in the process environment using a private local secret source.
Use a unique random ASCII password of at least 24 characters. Do not paste
credentials into URL parameters, command history, source control, or chat.
The private profile only accepts local connections and is not a remote
authentication solution. Launch locally with:

```sh
python -m uvicorn src.api.app:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Open http://127.0.0.1:8000/ (exact root) and use the browser's authentication
prompt to reach the dashboard; the root challenge establishes the origin-wide
Basic credential scope. Use a private browser window to avoid reusing the login.
Exit the shell or clear the secret environment variables when finished.

HTTP Basic is not encryption. Do not bind the service to a LAN address, publish
its port, or forward it through an unauthenticated proxy. The same-origin
dashboard has no user accounts, roles, revocation, session lifecycle, tenant
isolation, rate limiting, or fleet-ready deployment policy. Use a managed
identity boundary with TLS and authorization policies before external access.
Do not use real data or reuse these staging credentials externally.

```sh
python -m pytest -q tests/test_private_staging.py
```

## 3. Operator probes

- `GET /api/health` is **liveness**: it reports that the process is serving
  requests, not that data or a model is usable.
- `GET /api/ready` is **database readiness**: it checks a read-only connection,
  expected tables and a nonempty orders table. It returns 503 for missing or
  unreadable data, missing tables or an empty database; it returns 200 after
  the configured dataset becomes usable again. The probe does not create a
  database. SQLite lock waiting is capped at 0.25 seconds and the query progress
  callback interrupts slow SQLite statements (not stalled filesystem I/O).
- Both endpoints require credentials in private staging. No health probe requests
  a model, processes user prompts, or discloses raw exception text or filesystem
  paths. Readiness logs only allowlisted state transitions, not request headers
  or inputs. Configure application logging to emit INFO to capture recovery.
- This is not complete schema/data validation or model readiness; use the data
  quality checks and separate model evaluation for those. HTTP request budgets,
  workload saturation measurements, centralized alerting, and private load and
  incident drills remain open.

Reproduce the local HTTP fault/recovery rehearsal with
`python -m scripts.staging_smoke` (on Linux/macOS). It uses an ephemeral
127.0.0.1 port, scratch-only synthetic data and fresh credentials, then stops
the server. User datasets and the public demo are not involved.

## 4. Private staging analysis admission

A private staging process admits one active `POST /api/ask` analysis at a time,
across SQL, policy retrieval and combined routes. Excess authenticated analysis
requests receive HTTP 503 and `Retry-After: 1` instead of running a second
analysis. Health and KPI reads do not use the analysis slot. The slot is released
on success or failure when the analysis worker stops. Existing local-demo
behavior is unchanged.

Rehearse this with `python -m scripts.staging_smoke --admission`. The private
fixture holds exactly one request long enough to check the second request and
health. Releasing the first request allows it and a new request to return real
local policy retrieval, without Ollama or paid services. This is not a load test.

The budget is per process; multiple workers would multiply it. Keep one worker
in staging. The gate acts after JSON validation and is not a global HTTP
concurrency limit, rate limit, request-body byte limit, or timeout guarantee.
Those controls, SQL/model failure rehearsal and representative private load
measurements remain separate work before any remote ingress is considered.
