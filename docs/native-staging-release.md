# Native single-company staging release

This is a **local, single-company, synthetic-data staging recipe**, not a
production or internet-accessible service. It uses a single Uvicorn worker,
an authenticated loopback-only profile, and SQLite. It does not install Ollama;
policy evidence, fixed KPIs and anomalies work without it. Free-form model
inference is optional and not part of this release check.

## Install and prepare (Linux Bash, Python 3.12)

Use a chosen Git revision from your approved source. Use absolute, distinct
paths; the state directory must not exist and must be outside the checkout.
Set permissions before preparing data or entering credentials.

```bash
git rev-parse --verify HEAD
umask 077
export WORK_DIR="$HOME/enterpriseiq-staging-work"
mkdir -p "$WORK_DIR"
python3.12 -m venv "$WORK_DIR/venv"
source "$WORK_DIR/venv/bin/activate"
python -m pip install -r requirements-lock.txt
python -m pip check
python -m scripts.init_local_state "$WORK_DIR/state-v1"
export DATABASE_PATH="$WORK_DIR/state-v1/enterprise.db"
export API_ACCESS_PROFILE=private_staging
read -rp "Private staging username: " STAGING_USERNAME
read -rsp "Unique random printable ASCII password (24+ chars): " STAGING_PASSWORD
printf '\n'
export STAGING_USERNAME STAGING_PASSWORD
python -m uvicorn src.api.app:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers --no-access-log
```

Open **http://127.0.0.1:8000/** and respond to the browser challenge; the root
redirects to the same-origin dashboard. Request `/api/health` and `/api/ready`
through the authenticated session. Never put credentials in URL parameters,
command history, a committed file or a public artifact. Do not forward or
publish the port. Stop the server with Ctrl+C; unset the exported credentials
before using the shell for other work.

## Back up and verify restore

Use fresh paths below the same owner-only work directory. This verifies a
restored copy without replacing the active database.

```bash
mkdir "$WORK_DIR/recovery-v1"
python -m src.database.recovery backup "$DATABASE_PATH" "$WORK_DIR/recovery-v1/backup.db"
python -m src.database.recovery restore "$WORK_DIR/recovery-v1/backup.db" "$WORK_DIR/recovery-v1/check.db"
python -m scripts.recovery_drill --api
```

For a synthetic restore rehearsing the original dataset, stop the existing
server, set `DATABASE_PATH` to the verified `check.db`, restart the exact
loopback command, then recheck authenticated readiness and KPI values.
Never replace the active file in place. Keep the original database and backup.
The runbook covers business data only; replay journal and operational config
require their own state recovery design.

## Verify a clean source package

```bash
python3.12 -m scripts.check_native_release --ref HEAD
```

This uses `git archive` to exclude untracked leftovers, makes a fresh venv
outside the source tree, installs the recorded dependency versions and runs
`pip check`, initializes synthetic state outside the archive, verifies backup and
API restart, and exercises the admission and readiness recovery checks over
an ephemeral loopback port. Each command has a timeout and fails the release
on a nonzero result. Live pip access is needed unless using
`--wheelhouse /absolute/path/to/verified-wheels`. The lock records versions;
it is not a cryptographic artifact verification manifest.

If installation cannot reach the package index, use a verified offline
wheelhouse for the same OS/architecture/Python or leave the release unverified.
If startup cannot bind, check for an existing local service, then choose another
loopback port; do not bind externally. A ready response of 503 means to check the
configured database path, initialize only a fresh synthetic directory or restore
to a fresh path, and recheck. Keep the preexisting source/data unchanged.

Docker production staging is **not verified** by this recipe. The existing
Dockerfile is not a staging ingress configuration; don't treat its port or
healthcheck as a tested deployment for this profile. No TLS, identity provider,
multi-tenant isolation, paid hosting, throughput guarantee or public deployment
is implied.
