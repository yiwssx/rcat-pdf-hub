# RCAT PDF Hub — Unified Design System & Frontend Engineering V1.0 Master Tracker

Date started: **2026-10-19**  
Historical Candy baseline: `main` `5ba802415e8518b7469f6111cce499ba2cf66d35`\
Audit: [Phase A static audit](../audits/candy-ui-phase-a-2026-10-19.md)  
Status: **Phase 0 reconciliation and Phase 1 experiment · owner review pending**

## Objective / guardrails

This is the continuation of Candy UI, and the only tracker for V1. The current V4 shell supersedes the former palette assumption. Preserve the shipped identity and workflow pending approval. Reference main `2624c6fc8f92557711170b35c993cf0c3f66dbc1`. The owner authorized an isolated experiment alongside UI-A3. No permanent visual standards or system migration have been authorized.

[Audit reconciliation, dependencies and A01–A14](../audits/unified-v1/README.md) · [Coverage](../audits/unified-v1/coverage.md) · [ADR-0007](../adr/0007-unified-design-system.md) · [Spec](../audits/unified-v1/specification.md) · [Type trials](../audits/unified-v1/typography.md)

| V1 phase | Existing work and exit gate |
| --- | --- |
| 0 | UI-A1/A2 reconciled at source. Complete fixture, role and authenticated evidence gaps in A3. |
| 1 | UI-B1 experiment available. Review A–D, ADR and budget plan. Owner decisions remain open. |
| 2 | B1/B2 shared component variants and compatibility adapters only after approval. Verify keyboard and computed contracts. |
| 3 | D1 shell, navigation, dashboard, explorer, library and file details with role-safe fixtures. |
| 4 | C1–C3 and D2 across legacy, staged, T90 and job/result paths. Preserve order, payloads and flags. |
| 5 | D3 plus login, feedback, denial, recovery and global errors. Verify negative permissions. |
| 6 | E1 enforce approved tokens, component and screenshot contracts with existing dependency-aware gates. |
| 7 | E2 exact-head CI, independent acceptance, rollback and separately approved production verification. |

| ID | Phase / task | State | Dependency | Acceptance evidence |
| --- | --- | --- | --- | --- |
| UI-A1 | Read current code, ADRs and UI skills; identify sources of visual drift across user/Admin routes | **DONE** (source inspection) | none | audit report; baseline source SHA; evidence table A-01–A-10 |
| UI-A2 | Inventory route/state/viewport combinations, deterministic **mock-data** Playwright capture and screenshot artifact collection | **DONE (mock baseline only)** | A1 | PR #168 merged `9890d3f004ff276ccce4da267bfa50f7653c0bc2`; Web CI #39232638160 PASS; artifact `candy-ui-baseline` ID `12177877072` contains 42 PNGs + gallery; visual approval remains A3 |
| UI-A3 | Review screenshots, approve before/after criteria, severity and baseline with project owner | **PENDING** | A2 | signed-off baseline; exceptions recorded; Phase A closed |
| UI-B1 | Define shared presentation foundation (typography, spacing, surfaces, control scale, responsive breakpoints) | **EXPERIMENT ONLY** | A3 | inspected computed style/token table; no regressions at screenshot widths |
| UI-B2 | Consolidate redundant CSS overrides in limited scope, no blanket restyle | **TODO** | B1 | visual snapshots reviewed; Playwright, accessibility, CodeQL and build |
| UI-C1 | Fix selected-file row/grid and keyboard-friendly icon controls shared by one/multiple-file intakes | **TODO / P0** | B1 | one and multiple files, reorder/remove one-row alignment at desktop/mobile |
| UI-C2 | Balance upload/library layout and concise review CTA across 13 tools | **TODO / P1** | C1 | 13 routes with 0/1/2/many inputs; CTA visible at 1366×768 and 390×844 |
| UI-C3 | Align ToolWorkspace configuration/preview with intake and step indicator | **TODO** | C2 | all tool variants, input review/submit/preview, no payload/API change |
| UI-D1 | Unify Workspace / My Files / file-detail presentation and copy | **TODO** | B2 | empty/search/pagination/upload/error screens at seven widths and relevant boundaries |
| UI-D2 | Unify My Jobs, job status and result/download presentation | **TODO** | D1 | queued/running/completed/failed, expired/denied/output, valid download |
| UI-D3 | Apply visual foundation to six Admin areas, retaining isolation and audit controls | **TODO** | D2 | operator/viewer/admin negative permissions; responsive and accessible |
| UI-E1 | Automated screenshot comparisons, keyboard/a11y/contrast and long Thai filename checks | **TODO** | C/D | stable artifacts + approved diff thresholds, no hidden primary controls |
| UI-E2 | Final regression/readiness/rollback documentation and operator acceptance | **TODO** | E1 | CI, screenshots, diff review, production-mode deployment approval |

**State semantics:** `DONE` = explicit criterion proven; `TODO` = no implementation claimed; `PENDING` = waiting for evidence/approval; phases are NOT closed while any mandatory task is outstanding.

## Priority defects and ownership

- **P0 / A-01**: `tool-file-intake.tsx` reuses `.v3RecentFile` three-column grid for a row with four children in the multi-select case. Fix with dedicated selected-row presentation; does not change file IDs or processing order.
- **P1 / A-02–A-06**: fixed upload and card height, cramped 68/32 layout, multiple contradictory type scales, missing visual snapshot baseline.
- **P2 / A-07–A-10**: English/Thai mixture, raw MIME strings in user UI, inconsistent page headers and result/Admin spacing. Do not confuse these with a failure of API behavior.

## Explicit change control

1. **Read-only Phase A.** Store audits, test fixtures and baseline capture plans on a branch. No production web/Caddy/Gotenberg restart for evidence gathering.
2. **Design decision gate:** present reviewed desktop/mobile baseline and minimal foundation before changing visible UI. Preserve accepted ADR-0001 and ADR-0005 ownership/flow seams.
3. **Per-PR implementation:** one primary behavior/layout goal per PR; include source finding ID, screenshots before/after, and focused Playwright regression. CI success must not substitute for screenshot review.
4. **No unexpected libraries:** use current React/Next.js/CSS and installed repository skills unless a later independently reviewed need is demonstrated.
5. **Safety:** no production data in visual fixtures; no changes to authentication, file/job access checks, retention, quota, database migrations or Docker networks as UI work.
6. **Production:** server uses `docker-compose.yml` **plus** `docker-compose.prod.yml`. Deployment is an independent operator action after screenshot + runtime acceptance, with rollback instructions.
7. **Release:** do not retroactively reopen Phase 7 completion or mutate its historical tracker. This is a new, explicitly scoped UI unification workstream.

## Visual acceptance coverage

Dimensions include **1649×925, 1440×900, 1366×768, 1024×844, 768×1024, 390×844, 320×844**, breakpoint neighbors and short viewports.

Data states: **empty, selected, multi-select, loading, error, ready, completed, expired/denied** as applicable.  
Coverage: all [matrix rows](../audits/unified-v1/coverage.md), including gated states and restricted users.

Critical assertions:
- No unintended document-width horizontal scroll, clipped buttons, unreadable labels or invisible focus.
- Minimum practical hit-area of **44×44px** for action/icon controls (responsive exceptions documented).
- The selected file list keeps item number, filename, order/reorder/remove controls aligned.
- Main CTA is present in viewport and remains discoverable with long Thai names, browser zoom and mobile safe-area.
- Visual baselines are reviewed with deterministic font, content and browser settings; avoid brittle global pixel perfection thresholds.
- Job result/download remains owner-scoped and respects file expiry. Admin negative-permission states retain existing guarantees.

## Activity log

| Date | Scope | Evidence | Outcome |
| --- | --- | --- | --- |
| 2026-12-21 | V1 Phase 0/1 | [Draft #448 checks](https://github.com/yiwssx/rcat-pdf-hub/pull/448/checks), [Local results](../audits/unified-v1/README.md), [geometry](../audits/unified-v1/row-390.png) | Multi-input wrap reproduced. Candidate B recommended for review. A3, production equivalence and deployment remain open. |
| 2026-10-19 | A2 deterministic screenshot gallery | PR #168 merge `9890d3f004ff276ccce4da267bfa50f7653c0bc2`; Web CI #39232638160 PASS; CodeQL, Dependency Review PASS; `candy-ui-baseline` 42 PNG + HTML, downloaded and inspected representative operator/mobile/Admin images | **A2 DONE for synthetic screenshots; A3 operator sign-off and production verification PENDING** |
| 2026-10-19 | A1 baseline source audit and existing Skills inspection | `docs/audits/candy-ui-phase-a-2026-10-19.md`; source `5ba802415e8518b7469f6111cce499ba2cf66d35` | **Source audit completed. Phase A remains open for visual baseline.** |

## Handoff to next work period

1. Review the [desktop](../audits/unified-v1/comparison-1366.png) and [mobile](../audits/unified-v1/comparison-390.png) trials, ADR and historical A3 gaps. Record the owner's decision and any exceptions here.
2. Before shipping fonts prove transfer, fallback and layout stability within existing budgets. Retain the 17px body floor. Recheck the semver advisory after the separate dependency update.
3. Require explicit implementation authority for Phase 2. UI-C1 remains the first controlled intake fix after foundation approval. Merge and deployment are separate decisions.
