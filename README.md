# RCAT PDF Hub

A **self-hosted, API-first** PDF processing hub that lets multiple systems share a single PDF infrastructure stack without installing duplicate PDF engines in every project.

> Status: **0.6.0 — Phase 6 production hardening & scale** (released 2026-10-09)  
> Phase 7: **development/candidate handoff closed; production release pending separate authorization**  
> Deployment target: Docker Compose on institution-owned hardware with local volumes, NAS, or self-hosted S3-compatible storage  
> Cost policy: **zero-cost software/CI/CD** — no paid runners, paid CI/CD, or paid cloud services are required

## Documentation

See the [functional documentation index and immutable source map](docs/reference/README.md). GitHub Issues, not Markdown checkpoints, hold live work status.

## Core capabilities

### PDF & media processing

- Merge / split / select / rotate PDFs — qpdf
- Compression — Ghostscript
- Thai + English OCR — OCRmyPDF + Tesseract `tha+eng`
- PDF/A-2
- Word / Excel / PowerPoint / LibreOffice-compatible → PDF — Gotenberg
- Thai text watermarks — pypdf + ReportLab + Noto Sans Thai
- Page numbering and PDF stamps
- PDF preview → PNG — Poppler
- Batch JPEG / PNG / WebP / TIFF / BMP → PDF
- Multi-page PDF → PNG/JPEG ZIP archive
- Thumbnail page organizer with reorder / rotate / remove-page workflow
- File library with manual delete, bulk delete, and permanent-retention controls
- Job cancel/retry controls in the Web Console, with a separate `jobs:manage` scope and terminal-history cleanup

### Platform / security

- FastAPI + Next.js Web Console behind Caddy
- PostgreSQL metadata / job history
- Valkey + RQ asynchronous processing with explicit interactive / standard PDF / heavy workload queues
- Service API keys + scopes + revocation + tenant/service isolation for machine-to-machine integration
- HttpOnly Web Console sessions; users are never asked to paste a service API key into the browser
- OIDC Authorization Code + PKCE and LDAP/Active Directory sessions
- Per-service rate limits, daily job quotas, and storage quotas
- HMAC-signed short-lived download URLs
- Durable webhook retry / dead-letter queue / admin replay
- JSONL append-only audit trail
- ClamAV fail-closed scanning
- Local / NAS / explicit self-hosted S3-compatible storage
- Prometheus metrics + alert rules + OpenTelemetry OTLP tracing
- Paperless-ngx archive integration
- Alembic migrations, `/healthz`, and `/readyz`

### Phase 5 production maturity

- Web Console uses cookie sessions; when OIDC/LDAP are not configured, Next.js obtains an isolated non-admin session from an API endpoint that is reachable only on the internal Docker network
- Enabling OIDC or LDAP disables automatic Web Console login so institutional identity remains authoritative
- Service API keys remain available for machine-to-machine clients and administrative automation, not as a human login field
- Playwright browser regression coverage for both mocked APIs and the production Compose stack
- Local Admin HttpOnly session login for standalone deployments; no browser-entered bootstrap/API key
- Stable internal Web Console workspace identity across session renewal
- Upload signature validation for PDF, images, Office/OpenDocument and RTF inputs
- Admin runtime diagnostics for DB, Redis, queue/workers, storage write access, disk capacity, Gotenberg and PDF binaries
- Next.js security baseline `16.3.3`
- Optional management ports bind to `127.0.0.1` by default
- Local CI exposes visible commit statuses for both full-validation and direct-dependency lanes
- `make local-ci-doctor` checks executor health and GitHub status reporting
- PostgreSQL + storage backups with manifests and SHA-256 integrity verification
- Guarded restore + isolated disaster-recovery drill
- Prometheus alert rules for availability, 5xx errors, latency, queue backlog, and job failures
- Dependency-free load/latency smoke test reporting p50/p95/p99
- Unified `make release-readiness` production gate

### Phase 6 production hardening & scale

- Reproducible npm/Python dependency graphs plus source/image SBOM and vulnerability gates
- Hardened production Compose runtime and segmented production networks
- Dedicated interactive / standard / heavy RQ worker pools with per-queue observability
- Self-hosted Alertmanager, persistent Tempo traces and provisioned Grafana operations dashboard
- Explicit human `viewer` / `operator` / `admin` RBAC with fail-closed OIDC/LDAP group mapping
- Server-side file-library search/filter/sort/pagination with measured query indexes
- Dry-run DB ↔ storage reconciliation for local/NAS/self-hosted S3
- OpenAPI/frontend contract drift detection, backend coverage floor, accessibility gate and measured browser performance budgets

### Phase 7 development — completed candidate, not yet released

- Task-first PDF workflow: tool deep links, explicit file intake, per-tool configuration, durable job status/results, authenticated download and follow-on tools without reupload.
- My Files / My Jobs routes, Admin Overview/Jobs/Access/Storage/Diagnostics/Integrations, scoped RBAC and audited operations.
- Regression fix PR [#154](https://github.com/yiwssx/rcat-pdf-hub/pull/154) merged into `main` at `46f36cfc44692ee2821948ecebb7bc9c9757c172`.
- Ubuntu operator evidence: 116 backend tests, 61 browser E2E tests and one real Docker production-stack E2E passed; full local validation recorded the same SHA. Operator separately reported Doctor and code-mode Release Readiness PASS.
- **This closes development and code-candidate handoff, not the Phase 7 production release.** New tag/version, production release gates, verified backup/DR, deployment and rollback require explicit separate approval. Phase 6 release tag `v0.6.0` is unchanged.

See `PHASE3.md`, `PHASE4.md`, `PHASE5.md`, `PHASE6.md`, `PHASE7.md` for historical delivery and release-gate evidence. [GitHub Issues](https://github.com/yiwssx/rcat-pdf-hub/issues) alone track current work status; [#459](https://github.com/yiwssx/rcat-pdf-hub/issues/459) is the V5 UI/UX programme.

## Architecture

```text
Browser / Internal Systems
          |
          v
      Caddy :8080
       /       \
      v         v
 Next.js UI   FastAPI
      |          |
      |   +------+----------+
      |   |      |          |
      | PostgreSQL Valkey  Storage
      |          |      local/NAS/S3
      |          v
      |       RQ Worker
      | qpdf / OCRmyPDF / Gotenberg
      | pypdf / ReportLab / Pillow
      | Tesseract / Poppler
      |
      +-- internal Web Console session bootstrap --> FastAPI /internal/*

Cleanup Worker ------> retention / temp cleanup
Webhook Dispatcher --> retry / dead-letter delivery
Optional ------------> ClamAV / Prometheus / OTel / Paperless / SeaweedFS
```

Gotenberg, PostgreSQL, Valkey, ClamAV, object storage, and FastAPI's `/internal/*` routes must not be published directly to the Internet. External API requests should pass through the reviewed Caddy `/api/*` routes; Web Console session bootstrap is performed server-to-server by Next.js.

## Quick start

Requirements: Docker Engine + Docker Compose plugin. **8 GB RAM** is recommended when multiple OCR/Office jobs may run concurrently.

```bash
cp .env.example .env
make secrets
# Replace the placeholders in .env with the generated secrets.
make config
make up
```

Open:

- Web Console: `http://SERVER_IP:8080`
- Swagger: `http://SERVER_IP:8080/docs`
- Health: `http://SERVER_IP:8080/healthz`
- Readiness: `http://SERVER_IP:8080/readyz`

```bash
make ps
make logs
```

### One-command Google Workspace setup (RCAT)

On the RCAT Ubuntu host, **after** updating the repository and using its existing
`.env` (do not recreate it or replace unrelated service credentials):

```bash
make rcat-workspace-setup
make rcat-workspace-check
make release1-host-preflight
```

The interactive setup reuses an existing valid Google OAuth Client ID and Secret,
asking only for whichever is missing. It forces RCAT-only OIDC, secure sessions,
`https://pdf.rcat.ac.th` as the callback base, ClamAV fail-closed, and the R1
experimental conversion flag off. It preserves DB/API/password secrets and all
network bind/port settings, backs up `.env` locally with mode `0600`, and never
prints or uploads OAuth secrets. Re-run it safely; use
`python3 scripts/setup-rcat-workspace.py --rotate-client` only to replace both
OAuth credentials. The exact Google OAuth redirect URI must be
`https://pdf.rcat.ac.th/api/v1/auth/oidc/callback`. This does **not** deploy,
create Google Cloud credentials, provide HTTPS/DNS, or verify a live Workspace
login. Start the security-profile ClamAV service on the approved staging host
before runtime acceptance; do not enable Production without release gates.

### Production Compose override

Development keeps using `make up` / `make up-nas`. Production uses an explicit override so production-only defaults do not leak into the developer workflow:

```bash
make prod-config
make up-prod
# or, when /data is backed by the configured NAS path:
make up-prod-nas
```

`docker-compose.prod.yml` provides the production operational and runtime-hardening baseline:

- secure session cookies default to enabled;
- automatic anonymous Web Console bootstrap defaults to disabled;
- Docker JSON log rotation is enabled for all services;
- application containers run with a read-only root filesystem, `no-new-privileges`, and all Linux capabilities dropped;
- writable temporary space is explicit `tmpfs`, while document data remains on the existing data/NAS volumes;
- PID, memory, and CPU ceilings are defined for core and optional services and can be tuned through environment variables;
- production traffic is split across explicit edge, application, data, management, and egress networks; the application/data/management networks are internal;
- only Caddy is published for normal user/API traffic, while management UIs keep their existing trusted-interface binding.

Leave `PDFHUB_SESSION_COOKIE_SECURE` and `PDFHUB_WEB_CONSOLE_AUTO_LOGIN` blank in `.env` to use the development/production mode-aware defaults. Set them explicitly only when the deployment architecture requires an override.

The most commonly tuned production ceilings are documented in `.env.example` (API, worker, and Gotenberg). All remaining defaults are visible in `docker-compose.prod.yml`; change them only after observing actual host/resource usage.

Production Caddy requires an explicit `PDFHUB_PUBLIC_BIND_HOST`. Keep `127.0.0.1` when the reverse proxy is on the same host; when the upstream reverse proxy is on another machine, set this to the PDF Hub server's trusted LAN interface address rather than `0.0.0.0`.

Backup/restore tooling must use the same deployment mode through `PDFHUB_COMPOSE_MODE`:

- `default` — base Compose;
- `nas` — base + NAS override;
- `prod` — base + production override;
- `prod-nas` — base + production + NAS overrides.

### Upload failure: DNS / services not reachable

If the upload reports `[Errno -3] Temporary failure in name resolution`, the
Office-to-PDF font package is **not** the root cause. The API, Redis, database
or storage dependency may be inaccessible from the current Docker network.
An upload must complete before the task wizard can advance.

Run this **read-only** diagnostic on the Ubuntu server (choose the same Compose
mode already used by the deployment):

```bash
cd /opt/rcat-pdf-hub
PDFHUB_COMPOSE_MODE=prod make upload-dns-doctor
docker compose -f docker-compose.yml -f docker-compose.prod.yml \
  logs --tail=100 api caddy postgres valkey
```

Use `PDFHUB_COMPOSE_MODE=default` for base Compose, `nas` for NAS, or
`prod-nas` for production with NAS. The doctor runs *inside* the API
container and checks name resolution and TCP reachability to configured
PostgreSQL, Valkey, Gotenberg, and optional S3/ClamAV services. It never
prints credentials, alters database records or retries uploads.

If DNS fails, inspect `docker compose ... ps`, `docker network ls`, the
Compose override currently in use, and service logs. Do not replace
`PDFHUB_*` endpoints, edit `/etc/resolv.conf`, restart the entire stack,
run `down -v`, or delete application volumes as a blind workaround.
Because uploads are not guaranteed idempotent, inspect My Files before
retrying a request whose network response may have been interrupted.

### Office → PDF layout and Thai font fidelity

Office → PDF uses LibreOffice **inside the Gotenberg container**, not Microsoft Office.
The custom pinned Gotenberg image adds Thai fallback fonts.

The institution-provided `13Fonts.zip` contains **57 TTF files / 14 internal font
families**, including `TH SarabunPSK` and `TH Sarabun New`. The ZIP is
**not** checked into Git: font binaries are installed exclusively on the
trusted Ubuntu Docker build host after archive integrity verification.

```bash
cd /opt/rcat-pdf-hub
git pull --ff-only

# Transfer the original 13Fonts.zip to /tmp/13Fonts.zip on the Ubuntu host.
# Verify the full 57-file bundle then install atomically in the image build context:
python3 scripts/office_font_bundle.py /tmp/13Fonts.zip --verify-only
make office-font-install ZIP=/tmp/13Fonts.zip

# Production Compose: rebuild/recreate only Gotenberg. Drain Office jobs first.
docker compose -f docker-compose.yml -f docker-compose.prod.yml \
  up -d --build --no-deps gotenberg

# Verify the 57 binary hashes and that Fontconfig indexes all of them:
PDFHUB_COMPOSE_MODE=prod make office-font-bundle-doctor

# Verify exact Family names (not substitutes):
PDFHUB_COMPOSE_MODE=prod bash scripts/check-office-fonts.sh \
  "TH SarabunPSK" "TH Sarabun New"
```

For `prod-nas`, add the NAS Compose file and use
`PDFHUB_COMPOSE_MODE=prod-nas`; for development, omit the production
override and use the default doctor mode.

The archive must be supplied on the Ubuntu host. Installing fonts only on
the Ubuntu host (outside the Gotenberg image), API or worker containers does
not fix the Office → PDF converter. Files installed under
`ops/gotenberg/fonts/13fonts/` are ignored by Git but included in the
custom Gotenberg Docker build.

See [detailed font bundle instructions](ops/gotenberg/README.md). Compare
representative DOCX/XLSX/PPTX with PDF exports from Microsoft Office: even
exact fonts cannot guarantee pixel-identical rendering of all Microsoft Office
features.

## Authentication / service isolation

`PDFHUB_ADMIN_API_KEY` is a bootstrap/break-glass key with `*` scope. Use it only for administrative operations and never embed it in a browser application.

**Human Web Console authentication is session based.** The Web Console does not display a Service API Key input and does not store service credentials in React state or browser storage.

- If OIDC or LDAP is enabled, users authenticate with the configured institutional identity provider.
- Institutional groups map explicitly to `viewer`, `operator`, or `admin` via `PDFHUB_VIEWER_GROUPS`, `PDFHUB_OPERATOR_GROUPS`, and `PDFHUB_ADMIN_GROUPS`. An authenticated identity with no recognized mapping is denied rather than receiving default access.
- If neither OIDC nor LDAP is enabled, Next.js requests an isolated, non-admin Web Console session through `/internal/web-console/session` over the private Docker network. Sessions reuse the configured stable internal workspace principal so files and job history remain available after session renewal.
- Direct calls to `/api/v1/*` still require a valid session, bearer identity, or service API key. The internal session endpoint is intentionally not exposed by Caddy's public API matcher.

Admin authorization, scopes, quotas, and service isolation remain enforced at the API layer, which is the authoritative authorization boundary. The Admin Console displays the signed-in administrator's effective identity, authentication source, mapped role/groups, and resolved scopes from the API so operators can verify access without exposing credentials. Automatic Web Console sessions are never administrators; admin access must come from an authorized institutional identity or operator-side break-glass credential.

### Local Admin / persistent internal workspace

For a standalone RCAT deployment that does not yet use OIDC/LDAP, the normal Web Console uses a stable workspace principal (`web-console:<PDFHUB_WEB_CONSOLE_WORKSPACE_ID>`) instead of a new random identity for every session. Files therefore remain visible after a browser session expires.

Create the Local Admin password hash interactively:

```bash
make local-admin-hash
```

Put the printed hash in `.env`:

```env
PDFHUB_LOCAL_ADMIN_USERNAME=admin
PDFHUB_LOCAL_ADMIN_PASSWORD_HASH=scrypt:...
PDFHUB_WEB_CONSOLE_WORKSPACE_ID=rcat-default
PDFHUB_WEB_CONSOLE_AUTO_LOGIN=true
```

Then rebuild/restart the stack and open `/admin/login`. The password itself is never stored in the repository or sent to the Web Console as an API key. Local Admin creates the same HttpOnly session type as OIDC/LDAP and should remain a break-glass/operator account; use OIDC/LDAP for named institutional users when available.

Example: create a service key for another system:

```bash
curl -X POST http://localhost:8080/api/v1/admin/api-keys \
  -H "X-API-Key: YOUR_BOOTSTRAP_ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "student-system",
    "scopes": ["files:read", "files:write", "jobs:read", "pdf:merge", "pdf:compress"],
    "rate_limit_per_minute": 120,
    "daily_job_limit": 1000,
    "max_storage_mb": 2048,
    "webhook_url": null
  }'
```

The plaintext API key (`pdfh_...`) is returned only once. The database stores only a keyed digest combined with the server-side pepper.

## Core API

| Method | Endpoint | Scope |
|---|---|---|
| GET / POST | `/api/v1/files` | `files:read` / `files:write` |
| GET | `/api/v1/files/library` | `files:read` — server-side search/filter/sort/pagination with `total` |
| GET | `/api/v1/files/{id}/download` | `files:read` |
| POST | `/api/v1/files/{id}/signed-download` | `files:read` |
| GET | `/api/v1/files/{id}/preview` | `files:read` |
| GET | `/api/v1/files/{id}/pages` | `files:read` |
| POST | `/api/v1/files/{id}/retention` | `files:write` |
| DELETE | `/api/v1/files/{id}` | `files:write` |
| POST | `/api/v1/files/bulk-delete` | `files:write` |
| GET | `/api/v1/jobs` | `jobs:read` |
| POST | `/api/v1/jobs/{id}/cancel` | `jobs:manage` |
| POST | `/api/v1/jobs/{id}/retry` | `jobs:manage` + operation scope |
| DELETE | `/api/v1/jobs/terminal` | `jobs:manage` |
| POST | `/api/v1/pdf/merge` | `pdf:merge` |
| POST | `/api/v1/pdf/organize` | `pdf:split` |
| POST | `/api/v1/pdf/images-to-pdf` | `pdf:image-to-pdf` |
| POST | `/api/v1/pdf/pdf-to-images` | `pdf:pdf-to-image` |
| POST | `/api/v1/pdf/split` | `pdf:split` |
| POST | `/api/v1/pdf/rotate` | `pdf:rotate` |
| POST | `/api/v1/pdf/compress` | `pdf:compress` |
| POST | `/api/v1/pdf/ocr` | `pdf:ocr` |
| POST | `/api/v1/pdf/pdfa` | `pdf:pdfa` |
| POST | `/api/v1/pdf/office-to-pdf` | `pdf:convert` |
| POST | `/api/v1/pdf/watermark` | `pdf:watermark` |
| POST | `/api/v1/pdf/page-numbers` | `pdf:page-number` |
| POST | `/api/v1/pdf/stamp` | `pdf:stamp` |
| POST | `/api/v1/integrations/paperless/{file_id}` | `archive:paperless` |
| GET / POST / DELETE | `/api/v1/admin/api-keys...` | `admin:keys` |
| GET / PUT | `/api/v1/admin/service-policies...` | `admin:keys` |
| GET / POST | `/api/v1/admin/webhook-deliveries...` | `admin:keys` |
| GET | `/api/v1/admin/audit` | `admin:keys` |
| GET | `/api/v1/admin/storage-reconciliation` | `admin:keys` |

For the most accurate schema, use Swagger at `/docs`.

## Storage

Local storage is the default. NAS storage is supported through `docker-compose.nas.yml`.

Phase 6 includes a read-only storage reconciliation report at `GET /api/v1/admin/storage-reconciliation`. It compares database file metadata with managed local/NAS or self-hosted S3 objects and reports missing objects, orphan objects, size mismatches, backend mismatches, and ambiguous duplicate local names. The endpoint is deliberately dry-run/report-only: it never deletes, repairs, or rewrites storage.

S3-compatible mode requires an explicit `PDFHUB_S3_ENDPOINT_URL` to prevent unintended fallback to a commercial endpoint. A bundled self-hosted target is available:

```bash
make up-s3
```

```env
PDFHUB_STORAGE_BACKEND=s3
PDFHUB_S3_ENDPOINT_URL=http://seaweedfs:8333
PDFHUB_S3_BUCKET=pdfhub
PDFHUB_S3_ACCESS_KEY=<random>
PDFHUB_S3_SECRET_KEY=<random>
PDFHUB_S3_AUTO_CREATE_BUCKET=true
```

## Queue routing

Phase 6 classifies asynchronous document work before dedicated worker pools are introduced:

- `pdf-interactive`: organize, split, rotate, watermark, page numbers, stamp
- `pdf`: merge, compression, images-to-PDF
- `pdf-heavy`: OCR, PDF/A, Office conversion, PDF-to-images

The API routes new jobs and retries through the same central policy in `app.queue`. Unknown operation names fail closed. Each workload queue now has a dedicated RQ worker pool, so heavy OCR/Office work cannot consume the worker process reserved for interactive jobs.

Default execution timeouts are 10 minutes for interactive work, 30 minutes for standard PDF work, and 60 minutes for heavy work. Scale the pools independently:

```bash
INTERACTIVE_WORKERS=2 PDF_WORKERS=2 HEAVY_WORKERS=1 make scale-workers
# Production overlay:
INTERACTIVE_WORKERS=2 PDF_WORKERS=2 HEAVY_WORKERS=1 make scale-prod-workers
```

See `docs/adr/0002-job-queue-classes.md` and `docs/adr/0003-dedicated-worker-pools.md`.

## Optional self-hosted profiles

```bash
make up-security        # ClamAV
make up-observability   # Alertmanager + Prometheus + Tempo + OpenTelemetry Collector + Grafana
make up-archive         # Paperless-ngx
make up-s3              # SeaweedFS
```

Alertmanager, Prometheus, Tempo, OTLP, Grafana, and Paperless management ports bind to `PDFHUB_MANAGEMENT_BIND_HOST=127.0.0.1` by default. If another management network needs access, change this value deliberately to a trusted interface/IP.

Prometheus loads rules from `ops/prometheus/alerts.yml` and routes firing alerts to the bundled Alertmanager at `alertmanager:9093`. Alertmanager persists state in the `alertmanager_data` volume and exposes its operator UI on `PDFHUB_ALERTMANAGER_PORT` (default `9093`, loopback-only by default). The committed receiver intentionally keeps notification delivery self-hosted and operator-visible; institution-specific SMTP/webhook integrations can be added to `ops/alertmanager/alertmanager.yml` without changing application code.

OpenTelemetry Collector now exports traces to the bundled single-node Tempo backend instead of the debug exporter. Tempo persists its WAL and trace blocks in `tempo_data` and exposes the query API on `PDFHUB_TEMPO_PORT` (default `3200`, loopback-only by default). To emit application traces, set `PDFHUB_OTEL_ENDPOINT=http://otel-collector:4318/v1/traces` and restart the API; the collector forwards them over the private management network to Tempo.

Grafana is provisioned automatically with Prometheus and Tempo data sources plus the **RCAT PDF Hub — Operations** dashboard. The dashboard covers API availability, p95 latency, queue depth, worker capacity, queue-class failures, oldest queued-job age, processed-job duration, and filesystem storage capacity, with a direct link to Tempo trace exploration. It is exposed on `PDFHUB_GRAFANA_PORT` (default `3001`, loopback-only by default). Production Compose requires an explicit `PDFHUB_GRAFANA_ADMIN_PASSWORD`; generate one with `make secrets`.

## Validation / local CI

**CI policy and historical cutover:** [Lean CI policy and Ruleset cutover](docs/operations/ci-policy-and-ruleset-cutover.md).
GitHub Actions now provides the `ci/required` path-scoped check. Operators do not
need to run validation or DR drills to merge PRs. Historical commands below
remain for maintainers/incident diagnosis; do not install or restart polling
Local CI as part of the new workflow. Full Production release controls remain
separate and no deployment occurs merely because CI passes.

Development host baseline: Python **>=3.11,<4** for stdlib-only administration, Node **24** and Docker/Compose where needed; the application has **one canonical Python 3.12 runtime in Docker**. The previous multi-version CI matrix was retired after the GitHub Ruleset switched to `ci/required`. The host Python is used for standard-library-only orchestration; production API dependencies, import checks, API contract, migrations, and coverage run inside the **pinned Python 3.12 API image** with SHA-256-locked requirements. Keep the production image pinned for repeatable releases; do not downgrade or replace Ubuntu's system Python to run this project. Python 3.10 is end-of-life and unsupported by the OCRmyPDF 17.x runtime.

```bash
make validate-policy
make validate-ops
make validate-backend
make validate-frontend
make validate-e2e
make validate-compose
make validate-runtime
# Run all validation gates.
make validate-free
```

`validate-runtime` includes a production-stack browser flow through Caddy → production Next.js → real FastAPI → worker/storage.

Warnings and deprecations are treated as failures.

Legacy Local CI installation (retire after protected branch Ruleset cutover; **not required for new setup**):

```bash
make install-local-ci
make local-ci-status
make local-ci-doctor
```

Existing Local CI requires authenticated `gh` for legacy status reporting. The current Ruleset does not require `local-ci/validate-free`. Do not disable its timer until the cutover steps are confirmed; the backup timer is unrelated and must stay enabled.

The direct Dependabot npm forward-patch lane is restricted to bot-only PRs that advance exactly one direct dependency while updating both `apps/web/package.json` and `apps/web/package-lock.json`, and must pass `npm ci`, typecheck, production build, and browser smoke before squash merge. All other PRs use full `make validate-free` validation and are not auto-merged.

## Backup / restore / disaster recovery

Create a consistent backup of PostgreSQL + storage:

```bash
make backup
```

Backups are stored under `PDFHUB_BACKUP_ROOT` (default `./backups`) with `manifest.env` and `SHA256SUMS`. Local/NAS and self-hosted S3-compatible storage are supported.

Verify a backup:

```bash
BACKUP=./backups/20260831T120000Z make backup-verify
```

Restore is destructive and requires explicit confirmation:

```bash
PDFHUB_RESTORE_CONFIRM=YES \
BACKUP=./backups/20260831T120000Z \
make restore
```

After restore, the system flushes only Valkey DB 0, which contains ephemeral RQ state, then runs migrations and readiness checks. This prevents stale queued jobs from pointing to mismatched metadata/storage snapshots.

Run a disaster-recovery test in an isolated Compose project without touching the production project:

```bash
BACKUP=./backups/20260831T120000Z make dr-drill
```

Install the daily backup timer as a systemd user service:

```bash
make install-backup
make backup-status
```

The default schedule is 02:30 with 14-day retention. Configure it with `PDFHUB_BACKUP_ON_CALENDAR`, `PDFHUB_BACKUP_ROOT`, and `PDFHUB_BACKUP_RETENTION_DAYS`.

## Load / release readiness

Run the load smoke test without adding a Python dependency:

```bash
URL=http://localhost:8080 \
REQUESTS=100 CONCURRENCY=10 \
MAX_ERROR_RATE=0.01 MAX_P95_MS=1500 \
make load-smoke
```

Code-only release gate:

```bash
PDFHUB_RELEASE_MODE=code make release-readiness
```

The production gate requires a verifiable backup and a deployment URL. It runs a DR drill by default:

```bash
BACKUP=./backups/20260831T120000Z \
URL=https://pdf.example.org \
make release-readiness
```

## Production checklist

- Deploy with `docker-compose.prod.yml` (`make up-prod` or `make up-prod-nas`) and terminate TLS at the reviewed edge/reverse proxy
- Generate production secrets with `make secrets`; never use example/default secrets
- For Internet-facing deployments, enable OIDC or LDAP; this automatically disables anonymous Web Console session bootstrap
- For standalone/internal deployments, set a strong `PDFHUB_LOCAL_ADMIN_PASSWORD_HASH` generated by `make local-admin-hash`; do not use Local Admin as a shared day-to-day user account
- Set `PDFHUB_WEB_CONSOLE_WORKSPACE_ID` once and keep it stable so internal Workspace ownership remains consistent across sessions
- If automatic Web Console sessions are retained, restrict Caddy access to the intended institutional/trusted network
- Never publish the FastAPI container port or `/internal/*` routes directly
- Enable ClamAV fail-closed scanning for externally supplied files
- Restrict `PDFHUB_WEBHOOK_ALLOWED_HOSTS`
- Keep management ports on loopback or a trusted management network
- Enable the backup timer and test restore/DR periodically
- Review Prometheus alerts and connect rule routing to the selected internal alerting system
- Run `make release-readiness` before significant production releases

## Phase completion

- Phase 1 — MVP / core processing
- Phase 2 — advanced PDF, quota, audit, administration
- Phase 3 — production / enterprise foundation (`0.3.0`)
- Phase 4 — image conversion, signed delivery, durable webhook (`0.4.0`; `0.4.1` maintenance)
- Phase 5 — production maturity (`0.5.0`) — A/B/C implementation baseline complete
- **Phase 6 — production hardening & scale (`0.6.0`) — implementation baseline prepared for release**

## HDA-06: manual signed source-input candidate (not a deployable image)

The existing [manual source-input workflow](.github/workflows/manual-signed-source-inputs.yml) is restricted to `yiwssx` on reviewed `main`. It archives only Git-tracked source, records SHA-256 of the three application build recipes and their pinned dependency/font manifests, signs **both exact files** with GitHub artifact attestation, and stores a temporary candidate artifact for independent `gh attestation verify`. There is no GHCR push, Docker build, RCAT Host access, production deployment or automatic trigger.

This is **not** a signed release of the three built OCI images (`api`, `web`, `gotenberg`). The Gotenberg build additionally requires the institution-owned, appropriately licensed **57-file 13Fonts bundle**, represented only by [its SHA-256 fingerprint](ops/gotenberg/13fonts-manifest.json); font binaries are deliberately excluded from Git and public Actions. See [font handling](ops/gotenberg/README.md). Do not claim the runner-built Gotenberg image is the same as the image installed with local fonts, and do not publish the font files. API/Web OCI build digests, source-bound image attestations, actual Host image identity and separate Production approvals remain independent gates. The signer does not replace the established release readiness, backup/restore or institutional access controls.

## License

MIT applies to source code in this repository. See `LICENSE`; dependencies remain under their respective upstream licenses.
