# Phase 6 — Production Hardening & Scale

Status: **Phase 6 production release completed (v0.6.0)**

Phase 6 hardens RCAT PDF Hub for long-term self-hosted production operation while preserving the zero-paid-cloud policy and Docker Compose deployment model.

## Completed workstreams

### Reproducibility and supply chain
- committed reproducible npm and hash-pinned Python dependency locks;
- `npm ci` / `pip --require-hashes` validation paths;
- pinned Trivy source/image scanning;
- CycloneDX SBOM generation.

### Production runtime hardening
- explicit production Compose override;
- read-only application roots, dropped capabilities and `no-new-privileges`;
- explicit CPU/memory/PID/tmpfs ceilings;
- segmented edge/app/data/management/egress networks.

### Queue and worker isolation
- deterministic interactive / standard / heavy job classification;
- dedicated RQ worker pools;
- workload-specific timeouts and scaling;
- per-queue metrics and starvation/backlog alerts.

### Operations visibility
- bundled Alertmanager;
- persistent Tempo trace backend;
- provisioned Grafana operations dashboard;
- Prometheus/OTel integration on the private management plane.

### Human RBAC
- explicit `viewer`, `operator`, and `admin` roles;
- fail-closed OIDC/LDAP group-to-role mapping;
- role-bearing sessions with centrally recomputed scopes;
- Admin Console visibility for effective identity, role, groups and scopes.

### File-library scale and storage integrity
- server-side file search/filter/sort/pagination;
- measured query indexes including PostgreSQL trigram filename search;
- scalable paged Files UI;
- administrator-only dry-run DB ↔ storage reconciliation.

### Quality gates
- FastAPI OpenAPI ↔ frontend contract drift detection;
- backend statement-line coverage floor of **61.36%**;
- browser accessibility regression gate for critical/serious findings;
- measured browser performance budgets for `/` and `/files`.

## Release validation

Code and production readiness remain separate by design.

Code gate:

```bash
PDFHUB_RELEASE_MODE=code make release-readiness
```

Production gate requires operator-selected deployment evidence:

```bash
BACKUP=/path/to/verified-backup \
URL=https://intended-pdf-hub-endpoint \
make release-readiness
```

The production gate runs full zero-cost validation, source/image supply-chain checks, local-CI enforcement checks, backup verification, an isolated DR drill, and deployment-target load/latency smoke.

The Ubuntu production operator confirmed the complete release-readiness gate passed on 2026-10-09. The [published `v0.6.0` GitHub Release](https://github.com/yiwssx/rcat-pdf-hub/releases/tag/v0.6.0) and `refs/tags/v0.6.0` point to commit `73f1eee26ffaf594740a5af222cb885f2b8f82db` (the release-time `main` SHA). This completes Phase 6 / Task 6H.3. The operator-host log and exact tested SHA were not uploaded to GitHub for independent verification; the production gate result is recorded as operator-attested.

## Architecture decisions

- [ADR-0001 — Tool Workspace seam](docs/adr/0001-tool-workspace-seam.md)
- [ADR-0002 — Workload queue classes](docs/adr/0002-job-queue-classes.md)
- [ADR-0003 — Dedicated worker pools](docs/adr/0003-dedicated-worker-pools.md)
- [ADR-0004 — Human RBAC](docs/adr/0004-human-rbac.md)

## Immutable release baseline (2026-10-09)

Phase 6 target release: `0.6.0`. The following are historical release facts, not an active work tracker:

- 6H.1 — Targeted architecture cleanup, COMPLETE, PR #108.
- 6H.2 — Documentation / operational runbook reconciliation, COMPLETE, PR #109.
- 6H.3 — Release baseline and `v0.6.0` release, COMPLETE, PR #110 and #125 (operator-attested production gate; no independent host log).

[Historical Phase 6 workstream evidence](https://github.com/yiwssx/rcat-pdf-hub/blob/ae8860a80fc315aca85a907d40471ae25b1b8385/docs/workstreams/phase6-production-hardening-tracker.md) preserves its complete task table, activity log and closeout unchanged. Do not restart the completed phase. Any separately approved future work uses an existing applicable [GitHub Issue](https://github.com/yiwssx/rcat-pdf-hub/issues).
