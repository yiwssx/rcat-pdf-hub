# Unified Design System V1 · Phase 0 and isolated Phase 1

[V5 Master Issue #459](https://github.com/yiwssx/rcat-pdf-hub/issues/459) · [historical roadmap and evidence](https://github.com/yiwssx/rcat-pdf-hub/blob/ae8860a80fc315aca85a907d40471ae25b1b8385/docs/workstreams/candy-ui-unification-tracker.md) · [ADR-0007](../../adr/0007-unified-design-system.md) · [Draft specification and token inventory](specification.md) · [Component and route matrix](coverage.md) · [Typography report](typography.md) · [Desktop](comparison-1366.png) · [Mobile](comparison-390.png)

## Evidence reconciliation

The supplied `RCAT-PDF-Hub-Phase0-Architecture-Audit.md` Revision 1 (SHA-256 `abd563a154fdf27690c825288273e5b126a4a32948aa0c6d2620da8424651e42`) and inspected origin/main both point at `2624c6fc8f92557711170b35c993cf0c3f66dbc1`, tree `9c393faeef0b22a7fea5d1c52ec39898a64027bf`. Zero commit delta. The earlier [Candy audit](../candy-ui-phase-a-2026-10-19.md) predates V4. [Lean CI 50638678251](https://github.com/yiwssx/rcat-pdf-hub/actions/runs/50638678251) succeeded but skipped Node, Web and UI390. Prior CodeQL 50638678244 and publication 50638678223 do not certify this branch.

Imported findings follow §11 over the earlier login-only notes. Its 48 authenticated checks and 28 responsive observations were supplied evidence, with no verified production digest. In particular the 28px Explorer minimum and 10px text were sampled with T90 visible. Our default configuration shows 38px and 14px. The difference warrants equivalent fixtures, not a claim of resolution. Historical login action 52px and staged 46–48px can serve different purposes. The unifying criterion is equal role, state and context.

| Finding | Revalidation and consequence | Acceptance |
| --- | --- | --- |
| DS-01 | 73 app/component TSX files, 27 directly consuming the local UI source (26 aliases plus relative imports in super-admin-users). Four primitives, native controls and per-client markup. Inventory native exceptions by task. | A01, A04 |
| DS-02 | 17 CSS files, 3,103 split lines. Root loads globals → Tailwind theme/utilities → V3 → T90 → V4. Staged pages add local CSS. No direct visual-redesign import found. Preserve it pending proof. Unlayered form inheritance wins over layered type utilities. | A03, A04 |
| DS-03, DS-04 | Excluding visual-redesign, 82 literal font-size declarations from 7 through 10.x px, 20 negative tracking declarations, weight counts 750/850/900/950 = 9/22/31/6. These are lexical counts. Compare [actual glyphs and roles](typography.md) with §11.5 and the staged 23–32px heading clamp. | A02, A05 |
| DS-05 | Conflicting color and radius sources are mapped in [specification](specification.md). Candidate opaque pairs measured in the lab. | A03, A06 |
| DS-06 | Unmodified Button sm and Input resolve to 44px height and 17px/400 in Chromium and Firefox. min-h-11 constrains h-9. A global font rule masks the requested text-sm and text-base difference. Check both layers before changing primitives. | A02, A04 |
| DS-07, DS-09 | Drawer focus, disclosure, recovery, MIME display, glyph buttons and mixed-language states require the [component matrix](coverage.md). Four unavailable messages and five 404s in §11 remain distinct. | A04, A06, A09 |
| DS-08, Candy A-01 | Reproduced with two synthetic merge inputs. Child center Y relative to first row = 23, 23, 23, 66px at [1366](row-1366.png) and [390](row-390.png). Remove flows to a second row. Preserve order/selection and isolate the future layout fix. A-02/05 still have 315px minima and 1.35/.65 tracks. A-03/04 and A-06–10 remain mapped to foundation, visual review and core/admin work. | A05, A07, A08 |
| DS-10, DS-11 | Historical 42-shot artifact and current branch-specific UI390 capture do not establish V1 approval. [Coverage](coverage.md) traces all page templates, role restrictions, dynamic variants and T90 destinations. Default-off and registry checks retained. | A01, A07–A11 |

## Dependency compatibility

Node 24.22.3, npm 11.19.1, Debian 13. Manifest and lock pins matched. Clean installs on base and candidate each added 58 packages. Full npm ls succeeded. Checked installed package metadata including peer ranges and license, then built and tested. No registry component generation. [shadcn Tailwind 4 guide](https://ui.shadcn.com/docs/tailwind-v4) supports this React generation. The local new-york/slate RSC configuration has no independent shadcn runtime version.

| Exact pin | License | Compatibility evidence |
| --- | --- | --- |
| next 16.4.6, react and react-dom 19.2.9 | MIT | [Node ≥20.9](https://nextjs.org/docs/app/getting-started/installation), Next peers include ^19.0.0, DOM peer ^19.2.9. Production build and smoke. |
| @radix-ui/react-slot 1.5.3 | MIT | React ^19.0.0 accepted. [Slot](https://www.radix-ui.com/primitives/docs/utilities/slot) passes Button properties to one link. Keyboard and native semantics tested. No Dialog or Menu package introduced or certified. |
| class-variance-authority 0.7.1, clsx 2.1.1, tailwind-merge 3.7.3 | Apache-2.0, MIT, MIT | Local [variants](https://cva.style/docs/getting-started/variants) and cn exercised with default, outline and sm. |
| lucide-react 0.468.0 | ISC | Peer includes ^19.0.0-rc, satisfied by installed stable React. [Named icons](https://lucide.dev/guide/packages/lucide-react) rendered. |
| tailwindcss and @tailwindcss/postcss 4.3.5, postcss 8.5.35 | MIT | [Preflight](https://tailwindcss.com/docs/preflight) remains omitted. Lab initially added .table and the baseline probe .block via auto-detection. Two explicit scan exclusions restored byte identity of all 12 CSS chunks. |
| typescript 5.9.3, @types/node 24.3.3, @types/react 19.1.17, @types/react-dom 19.1.11 | Apache-2.0, MIT for types | React DOM types peer ^19.0.0. [JSX](https://www.typescriptlang.org/docs/handbook/jsx.html), strict typecheck, existing skipLibCheck setting. |
| @playwright/test 1.62.1, jiti 2.7.0 | Apache-2.0, MIT | Next optional test peer ^1.51.1. Playwright transforms JSX into descriptors incompatible with [React static rendering](https://react.dev/reference/react-dom/server/renderToStaticMarkup). Declare the already locked Tailwind loader directly for test-only TSX. Lock delta is one root dev declaration, zero new packages or pin changes. |

**Advisory remains open.** npm audit and npm audit --omit=dev report one moderate [GHSA-rfgr-cjwv-66j6](https://github.com/advisories/GHSA-rfgr-cjwv-66j6), zero high/critical. Same base and candidate full audit. Next → optional sharp 0.35.5 → semver 7.8.5. [PR 446](https://github.com/yiwssx/rcat-pdf-hub/pull/446) separately proposes 7.8.6. Recheck audit and lock after integration. No force install, override or security exception. Font provenance is in the [typography report](typography.md).

## Reproduction

Run from a clean checkout. Use isolated builds at the two revisions for comparison. Keep all feature flags at defaults.

```bash
python3 scripts/validate-tool-registry.py
python3 scripts/validate-release-policy.py
python3 -m unittest discover -s scripts/tests -p 'test_tool_registry.py'
python3 -m unittest discover -s scripts/tests -p 'test_ci_scope.py'
python3 -m unittest discover -s scripts/tests -p 'test_release1_gate.py'
cd apps/web
npm ci
npm ls --all
npm run typecheck
npm run build
sha256sum .next/static/chunks/*.css
npx playwright install --only-shell chromium firefox
CI=1 PDFHUB_E2E_SERVER_MODE=production npx playwright test tests/e2e/{pdf-hub.smoke,pdf-hub.ui-regression,design-baseline,t90-1-4c-default-off,t90-1-5-default-off}.spec.ts
RCAT_COMPARE=1 npx playwright test -c tests/design-lab --project chromium --project firefox --workers 2
npm audit
```

Run the audit separately from its production-only variant since each exits nonzero. Base excludes the new probe and lab. No web lint script exists. The lab reads production build output, runs without a server and writes HTML and screenshots under tests/design-lab/artifacts. The probe writes to test-results. For WebKit install the matching browser on a supported host and select its project. CI routing, permissions, snapshots and existing thresholds are unchanged. The new lab is a manual check at this phase.

## Regression results and acceptance

Local base smoke + UI regression 81 passed, one skipped. Candidate 84 passed including the five-route geometry probe and two default-off specs, one skipped (opt-in historical Candy capture). No retries. Lab 16 passed across Chromium 151.0.7922.34 and Firefox 153.0, including repeat captures and exact Chromium PNG comparison. WebKit 26.5 launch blocked by missing GTK4, Graphene, HarfBuzz ICU, Manette, Hyphen and GLESv2 libraries. Registry, release policy and 11 registry + 17 routing + 10 release gate tests passed.

| Criteria | Current evidence | Open gate |
| --- | --- | --- |
| A01, A13, A14 | Pinned source and [applicability matrix](coverage.md), historical login and §11 | Complete state executions and production identity |
| A02, A03, A04 | [Lab](../../../apps/web/tests/design-lab), candidate roles, default cascade and compiled CSS equality | Owner approval, catalog variants, literal enforcement and migration |
| A05, A06 | 62 widths, root resize, spacing, fallback, target, focus, contrast checks on specimens | Full screens, real browser zoom, hidden/overlapping states, AT, platforms and manual AA audit |
| A07 | [Desktop](comparison-1366.png) and [mobile](comparison-390.png) trial references. [Use the same environment](https://playwright.dev/docs/test-snapshots). Comparison only reads these files. | Owner review, state references and approved changes |
| A08, A09 | Mocked journeys and permission failures, default-off staged routes, release checks | Live stack, capability combinations, independent security review and advisory resolution |
| A10 | Base → candidate DCL 46 → 43ms on / and 37 → 36ms on /files. Identical DOM 326/199, resources 15/15, scripts 7/7, encoded bytes 228522/228581. Existing V3/V4 gates passed. | Real font loading, repeated field metrics and budget fit |
| A11 | Single tracker, proposed ADR and repository checks. Use the PR's checks for the current head. | Independent approval and enforcement |
| A12 | No deployment or production mutation | Separate owner authorization, identity, health, rollback and runtime acceptance |
