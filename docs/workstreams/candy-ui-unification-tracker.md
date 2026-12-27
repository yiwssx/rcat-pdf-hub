# RCAT PDF Hub — Unified Design System & Frontend Engineering V1.0 Master Tracker

Date started: **2026-10-19**  
Historical Candy baseline: `main` `5ba802415e8518b7469f6111cce499ba2cf66d35`\
Audit: [Phase A static audit](../audits/candy-ui-phase-a-2026-10-19.md)  
Status: **B accepted · Phase 2 code complete · Phase 2 acceptance and A3 pending**

## Objective / guardrails

This is the continuation of Candy UI, and the only tracker for V1. The current V4 shell supersedes the former palette assumption. Preserve the shipped identity and workflow pending approval. Synced main `a76be8455e295911f43d0fe5007db7540123a3d7`. The owner accepted B and authorized Phase 2 code and CI with Merge intake as the sole reference. No wider rollout is authorized.

[Audit reconciliation, dependencies and A01–A14](../audits/unified-v1/README.md) · [Coverage](../audits/unified-v1/coverage.md) · [ADR-0007](../adr/0007-unified-design-system.md) · [Spec](../audits/unified-v1/specification.md) · [Type trials](../audits/unified-v1/typography.md)

| V1 phase | Existing work and exit gate |
| --- | --- |
| 0 | UI-A1/A2 reconciled at source. Complete fixture, role and authenticated evidence gaps in A3. |
| 1 | Owner accepted B after the Merge trial. Broader visual acceptance remains open. |
| 2 | UI-B1/B2 code complete under owner authorization. Verify exact-head checks and review the [comparison](#phase-2--shared-foundation). |
| 3 | D1 [plan only](#phase-3-plan-only) for Dashboard, Workspace and My Files. Other surfaces deferred. |
| 4 | C1–C3 and D2 across legacy, staged, T90 and job/result paths. Preserve order, payloads and flags. |
| 5 | D3 plus login, feedback, denial, recovery and global errors. Verify negative permissions. |
| 6 | E1 enforce approved tokens, component and screenshot contracts with existing dependency-aware gates. |
| 7 | E2 exact-head CI, independent acceptance, rollback and separately approved production verification. |

| ID | Phase / task | State | Dependency | Acceptance evidence |
| --- | --- | --- | --- | --- |
| UI-A1 | Read current code, ADRs and UI skills; identify sources of visual drift across user/Admin routes | **DONE** (source inspection) | none | audit report; baseline source SHA; evidence table A-01–A-10 |
| UI-A2 | Inventory route/state/viewport combinations, deterministic **mock-data** Playwright capture and screenshot artifact collection | **DONE (mock baseline only)** | A1 | PR #168 merged `9890d3f004ff276ccce4da267bfa50f7653c0bc2`; Web CI #39232638160 PASS; artifact `candy-ui-baseline` ID `12177877072` contains 42 PNGs + gallery; visual approval remains A3 |
| UI-A3 | Review screenshots, approve before/after criteria, severity and baseline with project owner | **PENDING** | A2 | Authenticated and real-device evidence pending. Phase A remains open. |
| UI-B1 | Define shared presentation foundation (typography, spacing, surfaces, control scale, responsive breakpoints) | **CODE COMPLETE** | Owner-approved B | Scoped tokens, shadcn variants and compiled style assertions. A3 remains open. |
| UI-B2 | Consolidate redundant CSS overrides in limited scope, no blanket restyle | **CODE COMPLETE** | B1 | Merge intake only. Review [matched captures](#matched-merge-pdf-evidence) and exact-head CI. |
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

## Phase 2 sync and acceptance

[Sync commit c0dec26](https://github.com/yiwssx/rcat-pdf-hub/commit/c0dec26525101674a58bb0e986c15799630bd5cf) integrates the four reviewed main commits through [#454](https://github.com/yiwssx/rcat-pdf-hub/pull/454) without conflict. The synced web tree `597a075910f5f377fab75c4d63f9ed3dd2b24e26` matched `6facac2`. The follow-up below changes a Playwright spec only within apps/web. API, publisher, control scripts, workflows and budgets match `a76be84`. Policy checks now include component scope and passed 89 local tests. The [previous Lean CI](https://github.com/yiwssx/rcat-pdf-hub/actions/runs/51514800811) on `6facac2` passed 99 with one opt-in skip on attempt 2. Use [current checks](https://github.com/yiwssx/rcat-pdf-hub/pull/448/checks) and the [PR evidence](https://github.com/yiwssx/rcat-pdf-hub/pull/448) for the final test revision, exact SHA and run IDs. The [main source signing failure](https://github.com/yiwssx/rcat-pdf-hub/actions/runs/51634336909) at Web publication verification is separate from PR validation. No publication or deployment attempted here.

**Contrast regression in CI.** [Lean CI on d04376a](https://github.com/yiwssx/rcat-pdf-hub/actions/runs/51893960730/job/160441625814) passed both performance budgets at 51 and 25 ms but failed the Merge focus contrast probe (98 passed, one failure, one opt-in skip). At 1280 × 720, hover paints an opaque row. Keyboard focus without hover exposes the 94% white card over the V4 canvas. Reproduced locally with the pointer outside the row. The Playwright helper now composites solid sRGB layers before computing luminance and rejects unsupported backdrops. Tests check the same focused button with and without hover, half-white over black and rejection of a gradient. All three UI-B2 tests passed locally. Contrast requirements remain 3 for the outline and 4.5 for normal text. No application, fixture data, budget or workflow changes.

### Revalidation on the synced web tree

Recaptured [all 14 pairs](#matched-merge-pdf-evidence) against the same `8896699` trial at both text scales using Chromium 151, default flags, synthetic files and HTTP mocks. Measured fonts, geometry and full-page PNGs match the original records for both versions. Two new After viewport PNGs differ from the archived After files by 18 pixels at 1024/100% and 74 at 768/200%. Other routes show 17/18 byte-identical pairs. Images to PDF at 390 differs on 26 pixels in the top-right avatar by one RGB level. No additional font request. Keep the original baselines and review the small differences separately.

Three cold/warm visits per version show unchanged Merge font transfer of 56,336 / 0 bytes. Median resource transfer excluding HTML went from 292,931 / 3,687 to 294,046 / 3,687 bytes. Lab LCP went from 480 / 240 to 344 / 180 ms. The short-window shift proxy went from 0.00400 / 0.00230 to 0.00388 / 0.00218. Timing differs between sessions and does not establish a field improvement.

**Dashboard timing risk.** Previous CI measured 159 ms on / against a 136 ms limit, then 35 ms on the same revision. This time 24 alternating pairs on loopback used independent contexts, 12 pairs sharing Chromium and 12 launching a fresh browser per navigation. DOMContentLoaded medians were 54 ms for `8896699` and 65.5 ms for the synced build. Both exceeded 136 ms on 2/24 navigations. The two slow candidate loads reached HTML response end at 14 and 21 ms, DOM interactive at 172 and 197 ms and DOMContentLoaded at 172 and 198 ms. Both coincided with CPU throttling, which also occurred on fast loads. No font requests. No isolated root cause or evidence to justify a Dashboard or gate change. Keep the original V3 and V4 checks. These diagnostics are separate from CI.

**A3 remains pending.** Chromium forced colors and a separate text-spacing override at 320, 390 and 1366 each kept seven enabled review actions named and reachable via Tab (42 checks). No page overflow or clipping of the sampled filenames, review buttons or CTA. For owner review, record the actual revision, approved test identity and role, device, OS, browser, viewport, zoom, fonts and reproduction steps. Use non-sensitive files and separate authorized authenticated access. Check allowed and denied actions without exposing other users' data. On physical Android and iOS verify touch, Thai marks, safe areas and CTA clearance. On desktop verify browser and OS zoom, keyboard and high contrast. A human reviewer should check Thai reading order, selection and reorder announcements, errors and focus recovery with screen readers, then sign off the visual differences. Synthetic fixtures cannot establish these outcomes.

**A3 follow-up, 2026-12-26.** Exact-head Codex mock review found a desktop reverse-focus obstruction at CSS 200%. A targeted Playwright fixture with a scrolled review list reproduced this on `208ea8d`: [Lean CI 51918015688](https://github.com/yiwssx/rcat-pdf-hub/actions/runs/51918015688/job/160518364241) measured the CTA focus ring top at 54.703px while the sticky header ended at 72px. The Merge-only adapter now reserves top clearance and explicitly reveals the focused desktop CTA. A mounted, visually hidden status region reports reorder position and removal count in Thai; a DOM test checks both announcements. These are synthetic checks, not audible assistive-technology evidence. Full current-head CI and authenticated/real device/owner acceptance remain pending.

**Rollback boundary.** Keep the main integration and its publication safeguards. For a UI rollback through review follow the ordered list below, preserving this handoff as history and updating its status. Never roll back the main sync to withdraw the UI.

## Phase 3 plan only

Wait for Phase 2 acceptance and separate authorization. Reuse ADR-0007, existing primitives and the [coverage matrix](../audits/unified-v1/coverage.md). No implementation started.

1. **Dashboard · C1**. Baseline the mounted V4 dashboard at / with empty, loading, populated, denied and error states. Check recent files, counters, quick actions, picker, drop and duplicate-upload protection. Measure asset costs before opting in any subtree.
2. **Workspace · C1 selected document**. Verify opening a file in place, long Thai names, permitted action visibility, preview failure, focus return and back navigation. Keep shared shell and individual tool configuration outside this slice.
3. **My Files · C4**. Baseline /files with search, filters, sorting, paging, list/grid, selection, upload errors and expired entries. Check permission denial, download and cancellation without changing quota, retention or mutation semantics. Leave file detail as a navigation boundary.

For each slice compare identical role-safe fixtures at all seven widths, boundary neighbors and 200% text. Require keyboard, contrast, focus visibility, no clipping, approved differences and no collateral changes. Check cold/warm transfer, fallback and unchanged budgets before adoption. At 231,611 and 231,670 encoded bytes on / and /files the V4 headroom is only 22,081 and 22,089 bytes. Adding both B subsets (55,736 bytes) without savings would exceed those caps by 33,655 and 33,647 bytes. Verify a measured reduction before rollout or stop the slice. Keep the opt-in reversible per surface.

## Phase 2 · Shared foundation

**Owner decision · 2026-12-24.** B is the shared standard. The Phase 2 exception authorizes foundation code, Merge intake as the reference and CI while A3 stays open. Authenticated evidence tied to the current revision, real devices, OS zoom and manual assistive technology review are still pending. No authorization for another consumer, merge, deployment, flags or Production verification.

The [accepted trial](https://github.com/yiwssx/rcat-pdf-hub/commit/8896699319a76af57f8da4750c53d2122ffd9ff9) and [its CI](https://github.com/yiwssx/rcat-pdf-hub/actions/runs/51223205235) are the comparison point. Changes on PR #448 are `bacec04` (foundation and primitive variants), `bfd0be7` (Merge adapter and interaction tests) and `166559c` (role-based review assertions). The final evidence commit contains documentation and captures. Check [the PR head and runs](https://github.com/yiwssx/rcat-pdf-hub/pull/448/checks) for CI on the review revision.

### Role contract

[Foundation CSS](../../apps/web/components/ui/foundation.css) owns the `--rcat-*` properties. [Tailwind aliases](../../apps/web/app/tailwind.css) consume the same roles. [ADR-0007](../adr/0007-unified-design-system.md) defines adoption and rollback boundaries. The owner approved B and Phase 2 implementation. Dimensions beyond B are implementation choices for this review.

| Area | Resolved contract and scope |
| --- | --- |
| Type | Noto Sans Thai Looped with Noto Sans Thai and system fallbacks. Body 1.0625rem / 1.65, controls 1rem, field leading 1.7, metadata .875rem, title 2rem or 1.5rem through 30rem, section 1.25rem. 400/600/700 and normal Thai tracking. |
| Color and feedback | Ink, surface, canvas, dividers, selection and action use V4 roles. Support, edge, focus, error, warning, success, overlay and pressed colors are scoped. Use text or symbols alongside state. Check contrast at each adoption. |
| Controls | CVA and Slot use the same markers. Native text field and default button 48px, small/icon 44px and large 52px minimum at default root. Use natural growth, a 44px physical target floor, .625rem control corners, 1.25em Lucide icons and a 3px focus outline with 2px offset. Inactive scopes retain existing computed styles. |
| Layout | Quarter-rem spacing, responsive gutter, 83.75rem container, V4 panel radius and elevation, one track through 70rem then 2:3. The Merge adapter retains the 27rem local row transition, 800px width / 740px height CTA boundary and safe-area clearance. Keep shell breakpoints unchanged. |

The red test reproduced 17px/400 native small button text and 14px/500 on its Slot counterpart. Global unlayered font inheritance outranked layered utilities and the old minimum overruled small height. V1 now sets control type and minimum size on the primitive. The Merge adapter drops its button, input, icon, hover and focus duplicates. The unlayered V3 title and label selectors still need the scoped mapping. Remove it only after replacement markup passes the same tests.

### Matched Merge PDF evidence

Real Next standalone pages, default flags, Chromium 151 and the same three synthetic Thai/English filenames. Captures align the first action group in the viewport. Four recaptured Before PNGs match the archived trial byte for byte and link to the original files. All 28 images passed row, full-name and document-width checks. The icons stay together at 44 × 44px at normal size, including 320px. At double root size the 320px actions are 72 × 88px. The CTA remains fixed on mobile. Content scrolls behind it and focus checks cover the selected controls.

| Reference viewport | 100% | 200% root size |
| --- | --- | --- |
| 320 × 844 | [Before](../audits/unified-v1/phase-2/before-320-1x.png) · [After](../audits/unified-v1/phase-2/after-320-1x.png) | [Before](../audits/unified-v1/merge-pdf/after-320-2x.png) · [After](../audits/unified-v1/phase-2/after-320-2x.png) |
| 390 × 844 | [Before](../audits/unified-v1/merge-pdf/after-390-1x.png) · [After](../audits/unified-v1/phase-2/after-390-1x.png) | [Before](../audits/unified-v1/merge-pdf/after-390-2x.png) · [After](../audits/unified-v1/phase-2/after-390-2x.png) |
| 768 × 1024 | [Before](../audits/unified-v1/phase-2/before-768-1x.png) · [After](../audits/unified-v1/phase-2/after-768-1x.png) | [Before](../audits/unified-v1/phase-2/before-768-2x.png) · [After](../audits/unified-v1/phase-2/after-768-2x.png) |
| 1024 × 844 | [Before](../audits/unified-v1/phase-2/before-1024-1x.png) · [After](../audits/unified-v1/phase-2/after-1024-1x.png) | [Before](../audits/unified-v1/phase-2/before-1024-2x.png) · [After](../audits/unified-v1/phase-2/after-1024-2x.png) |
| 1366 × 768 | [Before](../audits/unified-v1/merge-pdf/after-1366-1x.png) · [After](../audits/unified-v1/phase-2/after-1366-1x.png) | [Before](../audits/unified-v1/phase-2/before-1366-2x.png) · [After](../audits/unified-v1/phase-2/after-1366-2x.png) |
| 1440 × 900 | [Before](../audits/unified-v1/phase-2/before-1440-1x.png) · [After](../audits/unified-v1/phase-2/after-1440-1x.png) | [Before](../audits/unified-v1/phase-2/before-1440-2x.png) · [After](../audits/unified-v1/phase-2/after-1440-2x.png) |
| 1649 × 925 | [Before](../audits/unified-v1/phase-2/before-1649-1x.png) · [After](../audits/unified-v1/phase-2/after-1649-1x.png) | [Before](../audits/unified-v1/phase-2/before-1649-2x.png) · [After](../audits/unified-v1/phase-2/after-1649-2x.png) |

[Before](../audits/unified-v1/phase-2/before.json) and [After](../audits/unified-v1/phase-2/after.json) include the file digests, actual rendered faces, row-relative x/y/width/height and computed attributes in family, size, leading, weight, tracking, height, minimum height, padding, border, radius, color and background order. Search height increased from 45.19px to 48px and desktop CTA from 44.39px to 48px. Mobile CTA stays 52px at 100%. At 390px and 200% its height rose from 70.80px to 96px. V4 solid action color, stronger control edges and distinct disabled fill replace inconsistent defaults.

[Other surfaces](../audits/unified-v1/phase-2/other-routes.json) compare 18 pairs of full-page PNG digests at 1366 and 390. Dashboard, tools, files, jobs, Admin overview, Admin login, Compress, Images to PDF and unauthenticated login all matched byte for byte with no font requests. These observations apply to the listed synthetic states only.

### Network and verification

Three cold browser contexts at 1366 × 768 with one warm navigation each, caching enabled and HTTP mocks over loopback. Median resource transfer excludes the HTML navigation. LCP and the sum of shifts without recent input are short lab observations through 900ms after readiness. No field-performance claim.

| Merge metric · cold / warm | Before | After |
| --- | --- | --- |
| All resources, bytes | 292,931 / 3,687 | 294,046 / 3,687 |
| Font transfer, bytes | 56,336 / 0 | 56,336 / 0 |
| Layout shift proxy | .00400 / .00230 | .00388 / .00218 |
| LCP, ms | 468 / 192 | 540 / 184 |

Cold transfer increased 1,115 bytes. Median cold LCP increased 72ms in this sample. Both OFL subsets and license match the original lab sources. Thai 29,600 and Latin 26,136 bytes are unchanged. The existing V3/V4 resource checks apply to / and /files. No dedicated Merge ceiling exists. Keep the defaults, blocked-font checks, security gates and policy thresholds unchanged.

Run `npm ci`, `npm run typecheck`, `npm run build` and `CI=1 PDFHUB_E2E_SERVER_MODE=production npm run test:e2e` in apps/web. The UI suite uses real shadcn/Slot markup with compiled styles, accessible names, measured contrast, invalid/pressed/disabled states, keyboard navigation, 200% text and breakpoint neighbors. Smoke covers the 14 ordered file flows, exact payload, mock job and download, scoped font requests and fallback. Review found duplicate geometry expectations, now consolidated by role. Local policy checks include 74 tests. Dependency work remains separate in [#446](https://github.com/yiwssx/rcat-pdf-hub/pull/446).

**Phase 2 rollback.** Undo the final role-locator refinement and the Playwright change in `a409a89` first, then `6facac2`, `166559c`, `bfd0be7` and `bacec04` in that order via review, retaining the main sync. Restore the trial asset paths, Merge-only CSS and original controls. Rebuild, rerun existing CI, verify the trial images, requests and payload. The earlier trial rollback below is separate. No data, API, host or flag change is involved.

## PR #448 · Merge PDF intake trial

Historical record through `8896699`. The rollback in this section applies only to the trial commits through that revision.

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
| 2026-12-26 | Phase 2 sync · UI-B1/B2 | [Synced evidence](#phase-2-sync-and-acceptance) · [PR #448](https://github.com/yiwssx/rcat-pdf-hub/pull/448) | Owner review and A3 pending. Phase 3 planning only. |
| 2026-12-24 | Phase 2 · UI-B1/B2 | [Implementation and evidence](#phase-2--shared-foundation) · [PR #448](https://github.com/yiwssx/rcat-pdf-hub/pull/448) | B accepted. Shared code and Merge reference only. Await Phase 2 review. |
| 2026-12-23 | UI-B1 / UI-C1 | [Merge trial](#pr-448--merge-pdf-intake-trial) · [checks](https://github.com/yiwssx/rcat-pdf-hub/pull/448/checks) | Scoped trial and CI only. Await visual review. |
| 2026-12-21 | V1 Phase 0/1 | [Draft #448 checks](https://github.com/yiwssx/rcat-pdf-hub/pull/448/checks), [Local results](../audits/unified-v1/README.md), [geometry](../audits/unified-v1/row-390.png) | Multi-input wrap reproduced. Candidate B recommended for review. A3, production equivalence and deployment remain open. |
| 2026-10-19 | A2 deterministic screenshot gallery | PR #168 merge `9890d3f004ff276ccce4da267bfa50f7653c0bc2`; Web CI #39232638160 PASS; CodeQL, Dependency Review PASS; `candy-ui-baseline` 42 PNG + HTML, downloaded and inspected representative operator/mobile/Admin images | **A2 DONE for synthetic screenshots; A3 operator sign-off and production verification PENDING** |
| 2026-10-19 | A1 baseline source audit and existing Skills inspection | `docs/audits/candy-ui-phase-a-2026-10-19.md`; source `5ba802415e8518b7469f6111cce499ba2cf66d35` | **Source audit completed. Phase A remains open for visual baseline.** |

## Handoff to next work period

1. Owner reviews Phase 2 evidence and CI. Keep A3 open for authenticated and device coverage.
2. After separate Phase 3 approval, baseline Dashboard, Workspace and My Files with role-safe fixtures. Adopt one bounded surface at a time. Recheck navigation and focus, loading and error states, file selection and permissions, comparison images and budgets.
3. Keep other phases, merge, deployment and Production flags behind explicit owner approval.
