# ADR-0007 · One presentation contract for the Workspace

**Proposed · 2026-12-21**. Direction authorized for Phase 0 and an isolated Phase 1. Owner review is outstanding for values, migration and visual references. Implements the DS-001 proposal in the supplied Revision 1. Status belongs in the [existing tracker](../workstreams/candy-ui-unification-tracker.md).

## Evidence and decision

[DS-01–11](../audits/unified-v1/README.md) show a small shared UI module beneath multiple generations of styles. The existing Button interface promises size variants, yet its small variant and the default field both resolve to 44px and 17px text under the built cascade. Native controls and the Tool Workspace can reach different outcomes with the same intended role. A global reset would also change PDF controls and administrative forms.

Keep Next and React. Extend the checked-in shadcn source, using CVA for variants, Radix where behavior warrants it and Lucide for named icons. The [trial contract](../audits/unified-v1/specification.md) puts typography and geometry behind a semantic CSS custom property interface. Bind Tailwind 4 theme utilities and scoped legacy adapters to the same roles after approval. Keep Preflight off. Test the resolved styles at the caller's seam before retiring any selector. Do not add a wrapper that only forwards the same props.

The shared UI module owns appearance, names, interaction and focus. Its depth comes from keeping the cascade, size exceptions and focus treatment local. A future selected-file row owns responsive geometry while selection/order remain with the intake. Removing that adapter should be safe only when both single and multi-file callers satisfy the same assertions. Retain [Tool Workspace](0001-tool-workspace-seam.md) configuration ownership, [human roles](0004-human-rbac.md), [task journeys](0005-task-first-journey.md) and [T90 planning constraints](0006-t90-central-tool-registry.md). A style must never determine authorization, route availability or submission.

## Alternatives and costs

- More route overrides leave leverage low. Each of the legacy and staged clients would still choose weights and dimensions at every call site.
- Wholesale regeneration risks losing the existing native field and Slot contracts. A second framework adds another cascade and dependency tree.
- An app route for previews would introduce a reachable interface. Instead render static React specimens under Playwright with the real compiled root stylesheet and native interactions. This cannot prove hydration, portalled focus or font loading on the network. Those require separate tests before adoption.

Keep test JSX and optional measurements outside the utility scan. No change to the production font payload is authorized. Withdraw the trial by reverting this scoped change through normal review, rebuilding and comparing CSS digests, routes, smoke tests and budgets. No data or configuration rollback is needed for the experiment. Future release rollback requires a verified prior artifact, owner authority and the existing operator checks.
