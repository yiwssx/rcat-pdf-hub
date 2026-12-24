# ADR-0007 · One presentation contract for the Workspace

**Accepted for Phase 2 · 2026-12-24**. The owner approved B (Noto Sans Thai Looped) as the shared standard after the Merge trial at `8896699`. Authorization covers the foundation, Merge intake reference and CI. Broader adoption, merge, deployment and Production verification require separate decisions. The [master tracker](../workstreams/candy-ui-unification-tracker.md#phase-2--shared-foundation) retains A3 and the original trial history.

## Decision

The [original findings](../audits/unified-v1/README.md) and [typography comparison](../audits/unified-v1/typography.md) informed this decision. Keep Next, React, checked-in shadcn/ui, CVA, Radix Slot, Lucide and Tailwind 4. Opt in at the approved subtree with `data-rcat-ui="v1"`. The only application owner of that attribute is [ToolFileIntake](../../apps/web/app/components/tool-file-intake.tsx) when `tool.id === "merge-pdf"`. It ends before configuration. Ancestors, other intakes and portals outside the subtree stay on the existing cascade.

- [Foundation](../../apps/web/components/ui/foundation.css) owns the semantic custom properties, type roles, layout constraints, focus and state styles. Use rem values at a 16px root. Body and filename are 17px with unitless 1.65 leading, controls 16px, metadata 14px, headings 32px through 24px at 30rem and below. Use 400 for copy and field values, 600 for actions, labels and names, 700 for headings. Thai spacing is normal.
- [Tailwind](../../apps/web/app/tailwind.css) imports the foundation and provides namespaced inline aliases and breakpoints. Keep Preflight off. The global unlayered `font: inherit` wins over layered utilities on native controls. The old `min-h-11` also defeats `h-9`. The scoped unlayered contract sets type and minimums on the actual element. CVA carries its class markers through native Button and Radix Slot. Input keeps native props and its forwarded ref. These markers have no rule outside V1.
- Small and icon actions have a 44px minimum at the default root, regular controls and inputs 48px and large actions 52px. Small uses less inline padding. Text may wrap and grow. Use a link with `asChild` only for navigation. Keep disabled actions native. Provide an accessible name for each icon button and hide decorative SVGs.
- [The Merge adapter](../../apps/web/app/components/merge-intake.css) translates V3 selectors and retains the file grid, grouped actions, focus clearance and fixed mobile CTA. A narrow container moves all three buttons together. Keep safe areas and shell breakpoints independent from type breakpoints. Retire this adapter only when replacement markup passes the same geometry, keyboard and ordered-payload tests.
- Self-host the two unchanged OFL subsets in the web build context. The unique CSS family uses swap and unicode ranges. There is no preload. Only an opted-in subtree selects this family. Monitor actual requests, V3/V4 budgets and text fallback before adopting any new route.

[Tool Workspace](0001-tool-workspace-seam.md), [human roles](0004-human-rbac.md), [task journeys](0005-task-first-journey.md) and [T90 constraints](0006-t90-central-tool-registry.md) retain their ownership. Presentation must never determine authorization, availability, order or submission.

## Alternatives and consequences

A reset could change administrative forms and PDF workspaces. Replacing the components could break native field and Slot semantics. Continuing independent overrides would leave the original computed-size mismatch. The scoped approach adds shared CSS bytes and requires an explicit opt-in per reviewed surface.

Playwright renders static React primitives under real compiled styles without adding a preview route. Separate tests cover the hydrated Merge page, blocked fonts, keyboard actions and mock download. See the [tracker](../workstreams/candy-ui-unification-tracker.md#phase-2--shared-foundation) for costs and rollback. Manual assistive technology, authenticated validation and real devices remain A3 work.
