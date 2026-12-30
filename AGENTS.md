# RCAT PDF Hub — Agent Guidance

This repository includes project-local agent skills under `.agents/skills/`.

## Skill routing

Use the smallest set of skills that fits the task. Do not activate every skill for every change.

### React / Next.js

- For work under `apps/web/**` that writes, reviews, or refactors React/Next.js code, read and apply `.agents/skills/vercel-react-best-practices/SKILL.md`. For detailed performance rules, use its compiled `AGENTS.md`.
- When a React module is becoming configurable through many booleans, has unclear state ownership, or needs a reusable interface, also apply `.agents/skills/vercel-composition-patterns/SKILL.md` and its compiled `AGENTS.md`.
- For visible UI/UX work — layout, typography, forms, responsive behavior, navigation, interaction states, or accessibility — also apply `.agents/skills/web-design-guidelines/SKILL.md`.

### Bugs and regressions

- When the user reports something broken, failing, flaky, or slow, start with `.agents/skills/diagnosing-bugs/SKILL.md`. Establish a reproducible pass/fail signal and root cause before changing production code.
- Once the failure is reproducible and the behavior has a suitable public seam, use `.agents/skills/tdd/SKILL.md` for the red → green implementation loop.
- For Python/FastAPI tests under `apps/api/**`, pair TDD with `.agents/skills/pytest-patterns/SKILL.md`.
- For browser-visible behavior under `apps/web/**`, pair TDD with `.agents/skills/playwright-testing/SKILL.md`. Prefer a regression test for responsive/layout bugs when the failure can be expressed through DOM, viewport, network, console, or screenshot assertions.

### Architecture

- For architecture reviews or architecture-changing refactors, explicitly read `.agents/skills/improve-codebase-architecture/SKILL.md` and `.agents/skills/codebase-design/SKILL.md` before proposing implementation.
- The architecture workflow's supporting skills are installed locally as `grilling` and `domain-modeling`. Use them only when the architecture workflow calls for them.
- Prefer YAGNI. Do not perform architecture churn merely to reduce file count or introduce abstractions.
- If `GLOSSARY.md` or ADRs under `docs/adr/` exist, treat them as domain/decision constraints and do not silently re-litigate them.

### Review before merge

- For non-trivial changes, run `.agents/skills/code-review/SKILL.md` after implementation and tests, before merge.
- Keep review findings separate from automated CI/security results. A green CI run does not replace code review.

## Workstream continuity

GitHub Issues are the single mutable workstream tracker. Record authorized scope, decisions, checklist, blockers, next action, exact PR/CI, release/receipt and acceptance evidence in the existing applicable issue. Use one Master Issue per substantial workstream; never create competing issues or an issue for an already-closed phase solely to restate history.
- Do not create or maintain Markdown work trackers, mirrored status tables or activity logs. Repository documentation is technical specification, ADR, runbook, contract or dated evidence; retain historical records by immutable Git commit links.
- Use [V5 UI/UX Master Issue #459](https://github.com/yiwssx/rcat-pdf-hub/issues/459) for the paused V5 workstream. The accepted Phase 2 Web release does not complete A3 or owner acceptance.
- For Phase 6/7, read `PHASE6.md`, `PHASE7.md`, ADR-0001/0004/0005 and the historical [Phase 6 evidence](https://github.com/yiwssx/rcat-pdf-hub/blob/ae8860a80fc315aca85a907d40471ae25b1b8385/docs/workstreams/phase6-production-hardening-tracker.md) / [Phase 7 evidence](https://github.com/yiwssx/rcat-pdf-hub/blob/ae8860a80fc315aca85a907d40471ae25b1b8385/docs/workstreams/phase7-experience-workflow-tracker.md). Both development scopes are closed; no new backlog or runtime work is implied.
- A merged planning PR is **not** authorization for implementation or release. Preserve ADR-0001 ToolWorkspace ownership, ADR-0004 RBAC, Phase 6 production safeguards and the immutable published `v0.6.0` tag.

## Human-triggered, evidence-aware task execution

- Before acting, inspect the current GitHub issue/PR, `main`/task branch, applicable CI, and the matching workstream record. Current GitHub evidence supersedes dated snapshots and conversation history; do not resume a completed item from an old checklist.
- For T90, use [Engineering-First Inventory](docs/evidence/tool-engineering-capability-inventory.md) for the bounded source capability status and [Issue #172](https://github.com/yiwssx/rcat-pdf-hub/issues/172) for its concluded Development scope. Independent T90 QA [#262](https://github.com/yiwssx/rcat-pdf-hub/issues/262), R1 QA [#308](https://github.com/yiwssx/rcat-pdf-hub/issues/308), CI maintenance [#195](https://github.com/yiwssx/rcat-pdf-hub/issues/195), and DR [#323](https://github.com/yiwssx/rcat-pdf-hub/issues/323) retain their own acceptance gates. The dated [Engineering-First Plan](https://github.com/yiwssx/rcat-pdf-hub/blob/ae8860a80fc315aca85a907d40471ae25b1b8385/docs/workstreams/t90-engineering-first-plan.md) is history, not an instruction to restart its old NEXT steps.
- Freeze the requested scope and Definition of Done. Prefer the smallest sufficient change inside the existing issue/PR; do not invent new issues, epics, workstreams, frameworks or acceptance campaigns to prolong a completed task.
- Reuse verifiable prior evidence only for the **same claim, relevant commit/artifact, configuration, and trust boundary**. If code or environment changes invalidate a claim, verify the affected delta. Keep existing required CI, security checks and reviews; never treat a historical PASS as proof for new code or live host health.
- A source-level `CODE COMPLETE` is not independent `VERIFIED`, a release, or host acceptance. Do not reopen accepted Development solely because separate QA/operations remain pending; do not silently promote incomplete QA to PASS.
- When a vendored skill calls for missing generic setup documents or repeated owner confirmation, first use the existing GitHub issue, documented acceptance criteria, ADRs and approved test seams. Request a decision only for a genuine ambiguity or protected operation; do not bypass safety-critical checks or explicit repo policy.
- Finish with `DONE`, `BLOCKED`, or a precise pending external check, citing the commit, PR and applicable evidence. Retry only with a concrete corrective hypothesis; stop rather than poll indefinitely or repeat unchanged checks.
- Production deployment, feature-flag activation, credential/permission changes, destructive data operations and live host acceptance remain separately authorized. A passing PR or an engineering checkpoint never grants those permissions.

## Project execution rules

- Preserve existing product behavior unless the task explicitly changes it.
- For web changes, prioritize eliminating async waterfalls and unnecessary client bundle work before micro-optimizations.
- Keep module interfaces smaller than their implementations; introduce a seam only when variation or testing leverage justifies it.
- Diagnose before patching. Prefer evidence from a failing test, HTTP request, browser reproduction, trace, or minimal harness over guesswork.
- Test user-visible behavior at the highest practical seam. Avoid tests coupled to private implementation details.
- Validate through the repository's existing CI and tests before merging.
- Third-party skills are guidance for development agents only; they are not part of the production runtime or application bundle.

See `.agents/README.md` for provenance and update commands.
