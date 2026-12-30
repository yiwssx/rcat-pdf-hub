# Validation — zero-cost production and release gate

RCAT PDF Hub validation must remain **100% free of paid CI/CD, paid runners, paid hosted build minutes and paid cloud-service requirements**.

## CI migration (2026-11-08)

See [CI-LEAN-00](docs/operations/ci-policy-and-ruleset-cutover.md). The new GitHub-hosted
`ci/required` check routes PRs by changed paths, and the production release
gate reuses the successful exact-commit result instead of repeating the full
suite. Legacy Local CI remains pending host retirement; the four-version Python matrix has been removed after the Ruleset migration:
Ruleset ID 25837608 should now require `ci/required`, CodeQL (both languages) and Dependency Review. Do not disable the old timer until host retirement is authorized.
Ubuntu's system Python is not the API runtime; the canonical API image is 3.12.

## Policy

- Lean CI checks relevant PR changes via GitHub-hosted Standard Runners. Full local validation remains a legacy transition path and must not be repeated by operators.
- GitHub-hosted Actions already provide Core API, Web, CodeQL, Dependency Review and the new Lean CI; Dependabot lanes remain separately guarded.
- The narrow Dependabot npm auto-merge lane requires `apps/web/package.json` and `apps/web/package-lock.json` to move together for a bot-only direct forward patch update, then revalidates the exact base/head before squash merge.
- A Dependabot Python security PR may advance exactly one existing direct pin in `apps/api/requirements.txt`. The matching `apps/api/requirements.lock` must be regenerated and synchronized before the full zero-cost gate can pass; the hosted lane remains read-only and never auto-merges.
- Any other nonstandard/security dependency PR remains owned by the local full-validation lane and is never auto-merged.
- Direct npm dependency patches must pass typecheck, production build and Playwright browser smoke before merge.
- `apps/web/package-lock.json` is committed as the reproducible frontend dependency graph; CI, Docker builds, local validation and dependency validation use `npm ci` and verify the manifest/lockfile are not mutated.
- Python/Node/container images and security baselines are explicit. Phase 5 uses the reviewed Next.js `16.3.x` security line and the reviewed Pillow 12.x floor `>=12.3.0,<13.0.0`.
- S3 mode requires an explicit self-hosted `PDFHUB_S3_ENDPOINT_URL`.
- Optional management services bind to loopback by default.
- Browser regression, operations scripts and production Compose flow are mandatory gates.
- Phase 6 release readiness generates CycloneDX SBOMs and runs pinned Trivy vulnerability scans; fixable CRITICAL dependency/image findings are blocking.
- Warnings and deprecations are treated as validation failures.

## Required local host

- Linux
- Host Python **>=3.11,<4** for stdlib-only operator scripts; no multi-version host installation is required. The application runtime is pinned Python 3.12 in Docker. The four GitHub host jobs are legacy checks pending Ruleset cutover.
- Node **24** + npm/npx
- Docker Engine + Docker Compose plugin
- Playwright-compatible Chromium runtime libraries
- Git, curl, flock
- GitHub CLI (`gh`) authenticated to the repository for local CI status reporting
- Linux kernel `vm.overcommit_memory=1` so Valkey can safely perform background save/replication operations without emitting a blocking runtime warning

Fresh Debian/Ubuntu Playwright bootstrap, after installing frontend dependencies:

```bash
cd apps/web
npm ci --no-audit --no-fund
npx playwright install-deps chromium
```

The project installs Chromium headless shell automatically during browser validation. It can also be preinstalled with:

```bash
make install-e2e-browser
```

## Validation commands

```bash
make validate-policy
make validate-ops
make validate-backend
make validate-frontend
make validate-e2e
make validate-compose
make validate-runtime
make validate-supply-chain-source
make validate-supply-chain-images
```

All gates:

```bash
make validate-free
```

### What each gate proves

`validate-policy` checks release metadata, frozen/security dependency baselines, zero-cost policy, completed Phase 5/6 controls, management binding, monitoring rules and CI architecture.

`validate-ops` syntax-checks backup/restore/DR/local-CI scripts and compiles Python operator tooling.

`validate-backend` first validates the direct manifest against the committed transitive lock using the host's standard library, then builds the canonical Python 3.12 API image. Only the **image** installs the full dependency graph with `pip --require-hashes`. Inside that same image, the gate runs `pip check`, warnings-as-errors imports, application compilation, API-contract validation, and fresh/adopted Alembic migration paths. Backend pytest/coverage then run in the same pinned image. The host never attempts to install the Python 3.12 lock with its own Python interpreter.

`validate-frontend` performs a warning-free `npm ci` from the committed lockfile, TypeScript typecheck and production Next.js build while ensuring package metadata and the lockfile are not mutated.

`validate-e2e` runs Playwright Chromium against the UI with mocked API responses. Protected mocks require the correct `X-API-Key`, so authentication propagation regressions cannot produce a false green result. Validation stages the already-built Next.js standalone artifact the same way as the production Web image (`public` plus `.next/static`) and launches `.next/standalone/server.js` directly. This avoids dev-only filesystem heuristics in detached Local CI worktrees and does not invoke `next start`, which is incompatible with `output: "standalone"`.

`validate-compose` validates development, all-profile, NAS, production, production-all-profile, and production+NAS Compose configurations.

`validate-runtime` uses an isolated `pdfhub-validation-<pid>` Compose project, builds production containers, checks `/healthz` and `/readyz`, runs API tests in the container, verifies the webhook dispatcher, then runs a real browser flow through **Caddy → production Next.js → real FastAPI → RQ worker/storage**: API-key login → upload → image-to-PDF job → download → preview. The validation stack allocates an available loopback HTTP port automatically instead of reusing the production port or a fixed host port. `PDFHUB_VALIDATION_HTTP_PORT` may be set only when an operator explicitly needs a fixed validation port.

## File-library query/index validation

Phase 6F.1 moves file-library search, filtering, sorting and pagination into SQL through `/api/v1/files/library`.

Phase 6F.2 indexes the measured query shapes rather than adding generic indexes:

- `source_system + created_at + id` for the default owner-scoped library view;
- `source_system + size + id` and `source_system + expires_at + id` for alternate server-side sorts;
- `source_system + content_type + created_at + id` for file-kind filtering;
- `source_system + lower(original_name) + id` for deterministic name ordering;
- PostgreSQL `pg_trgm` GIN on `lower(original_name)` for case-insensitive contains search.

The backend migration gate applies these indexes on a fresh SQLite database as a portability check; PostgreSQL additionally receives the trigram index used by production filename search.

Phase 6F.3 moves the dedicated `/files` screen to this paged contract. Search, kind, expiry, sort and page changes now issue server-side queries instead of filtering a preloaded browser array. The mocked Playwright gate verifies the query parameters and the UI-regression suite checks the paged controls on a narrow viewport.

Phase 6F.4 adds the administrator-only `/api/v1/admin/storage-reconciliation` report. Backend tests exercise local/NAS-style directories and self-hosted S3 listings for missing objects, orphan objects, size mismatches and duplicate local names. The response always declares `dry_run: true`; there is no repair or delete endpoint in this phase.

## OpenAPI ↔ frontend contract validation

Phase 6G.1 generates a canonical OpenAPI artifact directly from the FastAPI application and validates the frontend API client against it.

`apps/web/lib/api-contract.json` records the frontend-consumed method/path/response-schema contract. `scripts/validate-api-contract.py` fails when:

- a declared frontend endpoint or endpoint family disappears from OpenAPI;
- a named response schema changes;
- a frontend API call marker disappears;
- a new `/api/v1/` call is added to `apps/web/lib/api.ts` without being declared.

The validator writes `artifacts/contracts/openapi.json` for inspection/release evidence; generated artifacts remain untracked.

## Backend coverage non-regression gate

Phase 6G.2 runs the complete pytest suite under the repository-owned `scripts/backend-coverage.py` tracer. The metric covers Python statement lines in `apps/api/app/**/*.py` (excluding `__init__.py`) without adding a coverage-service or package dependency.

The accepted baseline was measured by Core API CI run `37519020885` at **61.36% (1,869 / 3,046 statement lines)**. `quality/backend-coverage-baseline.json` enforces the same 61.36% floor. Backend changes that reduce the measured percentage fail both Core API CI and the zero-cost backend gate.

Coverage enforcement, locked-package import checks, contract checks, and migrations execute inside the canonical API image built from `apps/api/Dockerfile`. Host Python version and packages therefore cannot change the measured test set, interpreter ABI, migrations, or statement execution. Local validation checks manifest/lock consistency with host stdlib-only tooling and writes container-measured coverage to `artifacts/quality/backend-coverage.json`. The host can use Python 3.11–3.14 without regenerating or installing the container's Python 3.12 lock. Full `make validate-free` still requires the documented Node, Docker, Compose, kernel and browser prerequisites.

The production-runtime pytest pass runs inside the hardened Compose API container with explicit test-only database, Redis, API-key, webhook, and download-signing settings. These overrides prevent operator `.env` credentials from changing test behavior, and pytest's cache provider is disabled because the production application filesystem is intentionally read-only.

## Automated accessibility regression gate

Phase 6G.3 extends the existing Playwright UI regression lane with a repository-owned DOM accessibility audit. The primary Workspace and dedicated Files route fail validation when the audit reports a **critical** or **serious** finding.

Blocking rules cover missing image alternatives, unnamed interactive controls, focusable content hidden from assistive technology, missing document language, duplicate IDs and positive tabindex. The implementation uses the existing browser runtime and introduces no hosted accessibility service or additional npm dependency.

## Frontend/browser performance regression baseline

Phase 6G.4 measures the primary Workspace and Files routes in the existing Chromium regression lane. Web CI run `37517934071` established the baseline:

| Route | DOM nodes | Resources | Script resources | Encoded bytes | DOMContentLoaded |
| --- | ---: | ---: | ---: | ---: | ---: |
| `/` | 224 | 23 | 15 | 838,452 | 137 ms |
| `/files` | 112 | 23 | 15 | 838,511 | 49 ms |

`quality/browser-performance-baseline.json` stores both the measured values and enforced ceilings. DOM/resource/byte budgets are 15% above the measured baseline. DOMContentLoaded uses a 4× measured ceiling to absorb shared-runner and Next.js development-server timing variance while still detecting large regressions. The Playwright test logs `PERF_BASELINE_CANDIDATE` on every run so future baseline changes remain evidence-backed.

## Queue routing validation

Task 6C.1 centralizes operation routing in `app.queue`. The backend test suite verifies the complete operation matrix, rejects unknown operations, checks configured queue selection, and requires the three queue names to remain distinct.

Task 6C.2 runs three independent worker services. `scripts/check-worker-pools.py` validates rendered Compose JSON and fails unless each pool consumes exactly one queue. Runtime validation starts all pools and applies the same hardening/network checks to each.

Queue execution timeouts are class-specific: interactive 600 seconds, standard PDF 1800 seconds, and heavy 3600 seconds by default. Scaling is independent through `make scale-workers` or `make scale-prod-workers`.

## Direct npm dependency validation

```bash
BASE_REF=origin/main make validate-dependency
```

The gate rejects:

- minor/major version changes
- added/removed dependency names
- multiple dependency changes
- changes outside `apps/web/package.json` and `apps/web/package-lock.json`
- package script/metadata drift
- non-forward patches

An eligible patch must keep the lockfile root manifest synchronized with `package.json` and still pass `npm ci`, typecheck, production build and browser smoke.

## Python dependency lock

The reviewed direct dependency manifest remains:

```text
apps/api/requirements.txt
```

The production/test installation graph is committed separately as:

```text
apps/api/requirements.lock
```

The lock is generated in the canonical pinned `python:3.12.14-slim-bookworm` image with `pip-tools==7.5.2`, independently of the host Python version, and every locked distribution must have SHA-256 hashes. This is **not** a floating production/runtime version: changing the image or regenerating the lock must be tested and reviewed in a separate PR.

Refresh it after an approved direct dependency change:

```bash
make lock-python
python3 scripts/check-python-lock.py
```

Docker builds and backend validation install from the lock with `pip --require-hashes`. A direct-manifest change with a stale lock intentionally fails validation.

## Python security dependency validation

The hosted Python security lane is intentionally narrower than a normal full PR workflow. Before any PR-supplied dependency is installed, it checks that:

- the author is `dependabot[bot]`
- the base branch is `main`
- changed files are limited to `apps/api/requirements.txt` and, when regenerated, `apps/api/requirements.lock`
- exactly one existing `name[extras]==x.y.z` pin advances
- no dependency name or extras set changes
- the raw manifest diff contains only the verified removed and added pin

The workflow then checks out trusted base code, materializes only the verified requirements state, sets up a reproducible Python 3.12 **workflow runner** and Node 24, and runs `make validate-free`. Host tooling compatibility is separately checked under Python 3.11, 3.12, 3.13 and 3.14 by Core API CI; the production/API image remains pinned. If the lock is absent or stale, validation fails until it is regenerated. The workflow has `contents: read` only and contains no merge job.

## Local CI

Install the systemd user executor:

```bash
make install-local-ci
make local-ci-status
make local-ci-doctor
```

The installer requires a reachable Docker daemon plus authenticated `gh` access. This is intentional: if GitHub status reporting is unavailable, PR enforcement must fail visibly instead of silently validating only `main`.

Each cycle:

1. fetches `origin/main`
2. runs `make validate-free` when main changes
3. records the exact fully validated main SHA on success, or records the failing main SHA on failure
4. continues PR routing even when current `main` fails, so a corrective or security PR cannot be starved behind a broken baseline
5. checks open non-draft PRs against current main
6. marks stale PR heads with `local-ci/validate-free = error`
7. routes normal/nonstandard PRs through full validation
8. posts `local-ci/validate-free` pending/success/failure/error
9. routes an eligible Dependabot direct npm patch to the dedicated local dependency lane only when current `main` is fully passing
10. posts `local-ci/dependency` pending/success/failure/error
11. rechecks main/head SHA before accepting a result
12. auto-merges only a validated eligible Dependabot forward npm patch
13. writes the most recent cycle timestamp/SHA locally

Normal PRs are **not auto-merged**. The local dependency auto-merge lane is suppressed while the current main SHA fails full validation.

Diagnostics:

```bash
make local-ci-doctor
journalctl --user -u rcat-pdf-hub-local-ci.service
```

`local-ci-doctor` checks tool versions, Docker/Compose, `vm.overcommit_memory=1` for Valkey, GitHub authentication/repository access, timer state, latest validated main and local-CI commit-status presence on current PR heads.

## Supply-chain validation

Phase 6 uses pinned Trivy `0.75.0` without a paid scanning service.

```bash
make validate-supply-chain-source
make validate-supply-chain-images
make validate-supply-chain
```

The source gate generates `artifacts/supply-chain/source.cdx.json`, vulnerability JSON and configuration findings. The image gate builds/scans the API and Web production images and emits per-image CycloneDX SBOMs and vulnerability JSON.

The blocking policy is deliberately narrow at this stage: **fixable CRITICAL** dependency/image vulnerabilities fail the gate. HIGH and unfixed CRITICAL findings remain reportable and require review. Phase 6B may promote specific container/configuration findings to blocking once the hardening baseline is implemented.

Generated supply-chain artifacts are ignored by Git and are intended to be retained with release evidence.

## Production Compose validation

Production runtime validation now uses the production overlay for the real-stack path. Local HTTP validation explicitly disables the Secure cookie flag and enables the internal test bootstrap so the browser smoke can run without weakening production defaults.

Production deployment is an explicit Compose overlay rather than a fork of the development stack:

```bash
make prod-config
make up-prod
make up-prod-nas
```

`docker-compose.prod.yml` is always combined with the base file. It supplies production-mode authentication defaults, bounded Docker log retention, the Task 6B.2 runtime-hardening baseline, and the Task 6B.3 network boundary. Application containers are read-only, drop all Linux capabilities, use `no-new-privileges`, and receive explicit writable `tmpfs` space plus PID/CPU/memory ceilings.

Production networking is split into `edge`, `app`, `data`, `management`, and `egress`. The app/data/management networks are Docker-internal, normal database/queue/conversion/application services publish no host ports, and Caddy binds only to the explicit `PDFHUB_PUBLIC_BIND_HOST`. The network policy is machine-checked from rendered Compose JSON.

Operator backup/restore scripts accept `PDFHUB_COMPOSE_MODE=prod` and `PDFHUB_COMPOSE_MODE=prod-nas` so backup metadata records the actual deployment shape.

## Phase 5 operational validation

### Backup integrity

```bash
make backup
BACKUP=./backups/<timestamp> make backup-verify
```

A backup includes PostgreSQL custom-format dump plus local/NAS data archive or self-hosted S3 object archive, `manifest.env` and `SHA256SUMS`.

### Restore

Restore is destructive and requires explicit acknowledgement:

```bash
PDFHUB_RESTORE_CONFIRM=YES \
BACKUP=./backups/<timestamp> \
make restore
```

The restore gate verifies checksums before replacement, clears only Valkey DB 0 ephemeral RQ state, runs migrations and waits for health/readiness.

### Disaster recovery drill

```bash
BACKUP=./backups/<timestamp> make dr-drill
```

The drill restores into a disposable isolated Compose project, validates health/readiness, executes a small load smoke and tears the environment down.

### Scheduled backup

```bash
make install-backup
make backup-status
```

Default schedule is daily at 02:30 with 14-day retention. Operators can set `PDFHUB_BACKUP_ON_CALENDAR`, `PDFHUB_BACKUP_ROOT` and `PDFHUB_BACKUP_RETENTION_DAYS` before installation.

### Monitoring

Prometheus loads `ops/prometheus/alerts.yml`. Rules cover:

- API scrape unavailable
- elevated 5xx ratio
- high p95 latency
- queue backlog
- repeated job failures

Prometheus rule routing/notification delivery is intentionally infrastructure-controlled; connect it to the institution's chosen internal alert receiver without introducing a commercial-service requirement.

### Load smoke

```bash
URL=http://localhost:8080 \
REQUESTS=100 CONCURRENCY=10 \
MAX_ERROR_RATE=0.01 MAX_P95_MS=1500 \
make load-smoke
```

The standard-library test reports throughput, error rate and mean/p50/p95/p99 latency and fails when configured thresholds are exceeded.

## Release readiness

Code-only gate:

```bash
PDFHUB_RELEASE_MODE=code make release-readiness
```

Production gate:

```bash
BACKUP=./backups/<timestamp> \
URL=https://pdf.example.org \
make release-readiness
```

Code mode additionally runs the source dependency/SBOM gate. Production mode also scans the production API/Web images and generates image SBOMs before backup verification, isolated DR drill and target load smoke. `PDFHUB_RELEASE_SKIP_DR=true` exists only for an explicit operator exception; a normal production release should not skip the DR drill.

## Release 0.6.0 acceptance baseline

- Phase 5A frontend/auth/management hardening retained
- Phase 5B local-CI/status/dependency security hardening retained
- Phase 5C backup/restore/DR/alerts/load/release tooling retained
- Phase 6 reproducibility/supply-chain, production runtime, queue isolation, operations visibility, RBAC, file-library scale and quality gates implemented
- Backend coverage floor remains 61.36%; OpenAPI/frontend, accessibility and measured browser-performance gates are enforced
- Web Console and FastAPI report `0.6.0`
- Next.js remains on the reviewed `16.3.x` security line
- prior Phase 3/4 feature baselines retained
- GitHub-hosted execution is restricted to the two guarded Dependabot workflows described above
- no paid infrastructure requirement

No paid cloud service is required for any validation, recovery or deployment step.
