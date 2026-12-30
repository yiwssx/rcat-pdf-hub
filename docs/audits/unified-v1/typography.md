# Typography evaluation · Phase 1 comparison

**Phase 2 decision.** The owner accepted B as the shared standard. See [ADR-0007](../../adr/0007-unified-design-system.md) and the [historical Merge evidence](https://github.com/yiwssx/rcat-pdf-hub/blob/ae8860a80fc315aca85a907d40471ae25b1b8385/docs/workstreams/candy-ui-unification-tracker.md#phase-2--shared-foundation). The comparisons and headroom estimates below are the original lab record.

Compare [1366px](comparison-1366.png) and [390px](comparison-390.png). The fixtures use the same Thai sentences, stacked vowels and tone marks, Thai digits, an English suffix, an editable filename, table disclosure, a Slot link and a disabled download. No file is processed. [Reproduction](README.md#reproduction).

**Recommend B for owner review.** It retains the 17px floor and traditional looped Thai forms. It has the same two-line filename at 390px as A, with 1,936 fewer font bytes. Standard and large scales both support resizing. C and D offer larger supporting text and controls at the cost of a third filename line and extra scrolling. These observations establish fit. Reading preference still needs Thai reader feedback. A retains the visual style of the currently declared first choice and remains viable.

| Lab ID | Variable face | Body / line height | Control / minimum | Metadata | Heading desktop → narrow | File text height at 390 |
| --- | --- | --- | --- | --- | --- | --- |
| A | Noto Sans Thai | 17 / 1.65 | 16 / 44 | 14 | 32 → 24 | 54.05 |
| B | Noto Sans Thai Looped | 17 / 1.65 | 16 / 44 | 14 | 32 → 24 | 55.05 |
| C | Noto Sans Thai | 18 / 1.70 | 17 / 48 | 15 | 34 → 24 | 88.19 |
| D | Noto Sans Thai Looped | 18 / 1.70 | 17 / 48 | 15 | 34 → 24 | 89.19 |

CSS px at 16px root, measured with Chromium. Unitless leading, rem dimensions, natural word/letter spacing, 400 copy, 600 filename/primary link/label, 700 heading and 1.5 heading leading. Input leading 1.7. Both sets reduce outer padding at 30rem. Compare A/B or C/D to isolate family. Across scales, spacing and control geometry vary together, so extra height cannot be attributed solely to type. These identifiers are local to the lab. Revision 1 §5 suggested a 16px body candidate, excluded by the active 17px floor.

## Rendered faces and cost

The [baseline probe](../../../apps/web/tests/e2e/design-baseline.spec.ts) observed the following under Debian 13, Chromium 151, synthetic operator and default flags at 1366×768. Buttons are minima over visible button boxes. Heights alone cannot determine WCAG 2.5.8 failures.

| Page | h1 size / CSS weight / tracking | Minimum button height / text | Actual h1 faces from CDP |
| --- | --- | --- | --- |
| / | 40 / 900 / −2.2 | 38 / 14 | NotoSansThai-Bold |
| /tools | 40 / 900 / −2.2 | 38 / 14 | LiberationSans-Bold + NotoSansThai-Bold |
| /files | 38 / 700 / −1.9 | 33 / 12 | NotoSansThai-Bold |
| /jobs | 38 / 700 / −1.9 | 36 / 12 | NotoSansThai-Bold |
| /tools/merge-pdf | 42 / 700 / −0.63 | 38 / 14 | LiberationSans-Bold + NotoSansThai-Bold |

The app requests Noto Sans Thai, Leelawadee UI, Tahoma, Arial, then generic sans. Different authored weights reached the same installed bold face. The [lab](../../../apps/web/tests/design-lab/specimen.tsx) uses two unmodified WOFF2 subsets per family with swap and 100–900 weight ranges. Chromium CSS.getPlatformFontsForNode reported 79 glyphs, all from the expected custom family for each tested mixed filename. Firefox loaded all four faces. Neither result proves complete Unicode coverage or cross-platform equivalence. Restrict these fixtures to the tested Thai and Latin ranges. Validate other scripts, rare marks, missing fonts and native numeric alignment on real devices.

[Fontsource](https://fontsource.org/) sources are `@fontsource-variable/noto-sans-thai@5.3.1` (v29, Thai 26,924 + Latin 30,748 = 57,672 bytes) and `@fontsource-variable/noto-sans-thai-looped@5.3.1` (v16, 29,600 + 26,136 = 55,736 bytes). Use `npm pack --ignore-scripts` at these exact versions and compare package/files/*-thai-wght-normal.woff2 and *-latin-wght-normal.woff2 with [fonts](fonts/). Both share the [OFL 1.1 notice](fonts/OFL.txt), also embedded in the offline specimen. No runtime download or production font configuration.

The current home measurement leaves 25,170 encoded bytes under the V4 maximum. Even the smaller two-subset candidate exceeds that headroom by 30,566 bytes if served additively on a cold visit. This is a risk estimate, not a measured network delta. **Do not ship a font switch** until an isolated real loading test meets the existing budgets for both routes, with cold/warm transfer, fallback, cache, CLS and LCP measurements. Avoid preloading every variant.

## Readability and accessibility

- Initially H2 scroll boxes exceeded client height by 2–4px at 320px, and an input by 2px at 200%. Increased heading line room, fixed the narrow override specificity and rebalanced field padding. No assertion threshold was relaxed.
- Four cards × 62 unique widths × four modes × two engines. Normal, root 200%, text spacing and system stack were tested separately. Tested paragraph size at least 17px and 34px respectively, full document reflow, local geometry with 1px rounding allowance, action overlap and 44px control targets. Details open for geometry. An initial specificity error kept B/D on the Looped face in fallback mode. The regression assertion now checks the computed family of every card, filename, input and link against the system stack before measuring. At 1366×551 users must scroll to reach the first card's action (bottom ~578px). The lab compares cards vertically and does not establish workspace CTA acceptance.
- Keyboard input, disclosure, named table, focus, hover, link activation, disabled action and anchor focus were exercised. Sampled opaque contrast ratios were 15.93 body, 7.03 metadata, 6.13 primary action, 3.94 field border and 8.27 focus against panel. These checks do not cover every state or assistive technology.
- Review [resize](https://www.w3.org/WAI/WCAG22/Understanding/resize-text.html), [spacing](https://www.w3.org/WAI/WCAG22/Understanding/text-spacing.html) and [reflow](https://www.w3.org/WAI/WCAG22/Understanding/reflow.html) with browser zoom, OS scaling, screen readers, forced colors, Safari, Windows, Android and iOS before approval. Root scaling does not simulate browser chrome or all zoom modes.
