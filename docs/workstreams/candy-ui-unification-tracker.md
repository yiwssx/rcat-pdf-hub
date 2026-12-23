# RCAT PDF Hub — Unified Design System & Frontend Engineering V1.0 Master Tracker

Date started: **2026-10-19**  
Historical Candy baseline: `main` `5ba802415e8518b7469f6111cce499ba2cf66d35`\
Audit: [Phase A static audit](../audits/candy-ui-phase-a-2026-10-19.md)  
Status: **Typography B · Merge intake trial only · owner visual review pending**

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
| UI-C1 | Fix selected-file row/grid and keyboard-friendly icon controls shared by one/multiple-file intakes | **MERGE TRIAL / P0** | B1 | Other tools pending. Verify one and multiple files, reorder/remove one-row alignment at desktop/mobile |
| UI-C2 | Balance upload/library layout and concise review CTA across 13 tools | **TODO / P1** | C1 | 13 routes with 0/1/2/many inputs; CTA visible at 1366×768 and 390×844 |
| UI-C3 | Align ToolWorkspace configuration/preview with intake and step indicator | **TODO** | C2 | all tool variants, input review/submit/preview, no payload/API change |
| UI-D1 | Unify Workspace / My Files / file-detail presentation and copy | **TODO** | B2 | empty/search/pagination/upload/error screens at seven widths and relevant boundaries |
| UI-D2 | Unify My Jobs, job status and result/download presentation | **TODO** | D1 | queued/running/completed/failed, expired/denied/output, valid download |
| UI-D3 | Apply visual foundation to six Admin areas, retaining isolation and audit controls | **TODO** | D2 | operator/viewer/admin negative permissions; responsive and accessible |
| UI-E1 | Automated screenshot comparisons, keyboard/a11y/contrast and long Thai filename checks | **TODO** | C/D | stable artifacts + approved diff thresholds, no hidden primary controls |
| UI-E2 | Final regression/readiness/rollback documentation and operator acceptance | **TODO** | E1 | CI, screenshots, diff review, production-mode deployment approval |

**State semantics:** `DONE` = explicit criterion proven; `TODO` = no implementation claimed; `PENDING` = waiting for evidence/approval; phases are NOT closed while any mandatory task is outstanding.

## Priority defects and ownership

- **P0 / A-01**: Merge has a scoped trial below. Other multi-input tools remain pending. The original `tool-file-intake.tsx` reuses `.v3RecentFile` three-column grid for a row with four children in the multi-select case. Fix with dedicated selected-row presentation; does not change file IDs or processing order.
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

## PR #448 · Merge PDF intake trial

The owner authorized typography B, the selected-file action fix and CI on `feature/unified-design-system-v1`. The scope ends before configuration. No flag, API, permissions, data policy, shared font, deployment or merge change. The source before this trial is [1ab701e](https://github.com/yiwssx/rcat-pdf-hub/commit/1ab701ee28839ab0ac5f9a8c96e34f5a79817f5d). Its [Lean CI](https://github.com/yiwssx/rcat-pdf-hub/actions/runs/51002863163) is historical. Use [PR checks](https://github.com/yiwssx/rcat-pdf-hub/pull/448/checks) for the current head.

### UI-C1 · Chromium 151 · synthetic operator

The original three-column grid received four children. The failing 1366px test found split actions, undersized targets and clipped names. Merge now has one labelled group of three shadcn buttons with Lucide icons per file. The whole group wraps below the name in a narrow container. Keyboard focus follows the moved file, switches arrows at boundaries and moves to the adjacent remove action or search after removal. The ready summary stays visible on desktop until it reaches its normal position. Tab and Space select all three files with hit testing at the top and bottom of each checkbox and each enabled review action. This covers the third checkbox previously obscured by the ready summary at 1366 and 390. The smoke test verifies the full CTA is in view at all 14 combinations.

| Built route with the same three Thai/English filenames | Before | After | Up / down / remove size after |
| --- | --- | --- | --- |
| 1366 × 768 | [Before](../audits/unified-v1/merge-pdf/before-1366-1x.png) | [After](../audits/unified-v1/merge-pdf/after-1366-1x.png) | 44 × 44 each, same line as name |
| 390 × 844 | [Before](../audits/unified-v1/merge-pdf/before-390-1x.png) | [After](../audits/unified-v1/merge-pdf/after-390-1x.png) | 44 × 44 each, grouped below name |
| 390 × 844, 200% root | [Before](../audits/unified-v1/merge-pdf/before-390-2x.png) | [After](../audits/unified-v1/merge-pdf/after-390-2x.png) | 88 × 88 each |
| 320 × 844, 200% root | [Before](../audits/unified-v1/merge-pdf/before-320-2x.png) | [After](../audits/unified-v1/merge-pdf/after-320-2x.png) | 72 × 88 each |

[Before observations](../audits/unified-v1/merge-pdf/before.json) and [after observations](../audits/unified-v1/merge-pdf/after.json) include computed family, size, line height, weight, tracking, actual CDP faces and row-relative x/y/width/height in CSS pixels. At 1366 the previous arrow tops were 7 and remove was 49.34. All three now start at 6. Noto Sans Thai Looped renders the selected names. At 100%, body and filename are 17/28.05px (400/600), controls 16px, metadata 14px, heading 32px or 24px at 480 and below (700). Normal tracking. Selected metadata uses V4 text on pale accent (13.54:1). Long names increase vertical scrolling. At 200% a complete row can exceed the usable viewport height.

### Transfer and regression gates

Three independent cold contexts each followed by a warm navigation at 1366 × 768, real standalone build on loopback, HTTP mock API with browser caching enabled. Resource Timing totals exclude the navigation document. The font tuples are file, transferSize and encodedBodySize in bytes. Median LCP and sum of layout shifts without recent input were observed through 900ms after file readiness and font settlement. These short lab samples vary with host load and cannot establish field performance.

| Variant | Total resource transfer cold / warm | Font transfer cold / warm | CLS proxy cold / warm | LCP ms cold / warm |
| --- | --- | --- | --- | --- |
| Before | 234,321 / 3,687 | 0 / 0 | .00376 / .00376 | 516 / 616 |
| B | 292,937 / 3,687 | 56,336 / 0 | 0.00400 / 0.00230 | 720 / 468 |

Cold transfer increased 58,616 bytes. The OFL subsets are byte-identical copies of the [lab sources](../audits/unified-v1/fonts/) inside the web Docker context (29,600 Thai + 26,136 Latin). Only `.mergeIntake` requests them, with swap and a local sans fallback. The smoke suite checks both requests on Merge, blocked WOFF2 at 320 and zero font requests on /, /files, /jobs, /admin, /admin/login, /tools/compress and /tools/images-to-pdf. Existing V3/V4 ceilings cover / and /files. There is no equivalent checked-in ceiling for Merge.

Run `npm ci`, `npm run typecheck`, `npm run build` and `CI=1 PDFHUB_E2E_SERVER_MODE=production npm run test:e2e` under apps/web. The existing smoke file tests 320/390/768/1024/1366/1440/1649 at 100% and 200% root size, enabled/disabled states, focus, grouping, overflow, reorder, removal, exact POST body (file-pdf-2 then file-pdf-1), mocked job and merged.pdf download. Repo routing, release policy and 74 policy tests passed locally. See PR checks for the exact revision and full suite results. Real PDF processing, device/AT, visual approval, system rollout and production remain open.

Rollback through review by reverting only the Merge trial commits after 1ab701e in reverse order, including scoped assets, styles, intake, tests and evidence. Rebuild and rerun the existing gates. No data migration, feature flag or host action is involved.

## Activity log

| Date | Scope | Evidence | Outcome |
| --- | --- | --- | --- |
| 2026-12-23 | UI-B1 / UI-C1 | [Merge trial](#pr-448--merge-pdf-intake-trial) · [checks](https://github.com/yiwssx/rcat-pdf-hub/pull/448/checks) | Scoped trial and CI only. Await visual review. |
| 2026-12-21 | V1 Phase 0/1 | [Draft #448 checks](https://github.com/yiwssx/rcat-pdf-hub/pull/448/checks), [Local results](../audits/unified-v1/README.md), [geometry](../audits/unified-v1/row-390.png) | Multi-input wrap reproduced. Candidate B recommended for review. A3, production equivalence and deployment remain open. |
| 2026-10-19 | A2 deterministic screenshot gallery | PR #168 merge `9890d3f004ff276ccce4da267bfa50f7653c0bc2`; Web CI #39232638160 PASS; CodeQL, Dependency Review PASS; `candy-ui-baseline` 42 PNG + HTML, downloaded and inspected representative operator/mobile/Admin images | **A2 DONE for synthetic screenshots; A3 operator sign-off and production verification PENDING** |
| 2026-10-19 | A1 baseline source audit and existing Skills inspection | `docs/audits/candy-ui-phase-a-2026-10-19.md`; source `5ba802415e8518b7469f6111cce499ba2cf66d35` | **Source audit completed. Phase A remains open for visual baseline.** |

## Handoff to next work period

1. Review the Merge intake captures, exact-head checks and cold transfer delta. Record the owner’s decision and any A3 exceptions here.
2. Keep wider UI-C1 work, Phase 2 and global font changes pending explicit authority. Recheck the semver advisory with the separate dependency change.
3. Merge, deployment and runtime acceptance remain separate decisions.
