# Phase 0 · Frontend inventory and acceptance matrix

Source at `2624c6fc8f92557711170b35c993cf0c3f66dbc1`. The [V5 Master Issue #459](https://github.com/yiwssx/rcat-pdf-hub/issues/459) owns status. This matrix records **source applicability**. All rows still require reviewed visual acceptance on the implementation revision. A spec reference identifies reusable assertions or fixtures, without implying execution or full state coverage.

[App Router](../../../apps/web/app) has **27 page entries**. Ten core entries include one dynamic tool page, and 17 staged entries have separate route guards. `/web-auth/session` is a POST handler with no UI. Source paths below start at `apps/web`. Core modules live under [app/components](../../../apps/web/app/components) unless stated. Reference identifiers in [tests/e2e](../../../apps/web/tests/e2e) use baseline line numbers.

- **S** = `pdf-hub.smoke.spec.ts`, **U** = `pdf-hub.ui-regression.spec.ts`, **V** = opt-in `ui390-visual-evidence.spec.ts`. **Gap** means a direct case is still needed. S1574 (DS-10) is the historical opt-in 42-shot gallery. Its `.v3Header` locator points to the old `AppHeader`, while the current `V4AppShell` renders `.v4Topbar`. Review the captured revision and selectors before baseline reuse.
- **Roles** follow [rbac.py](../../../apps/api/app/rbac.py). Exercise unauthenticated and expired sessions, viewer (file/job reads), operator (configured scopes), admin and super_admin (wildcard, with additional role checks). For every guarded action use allowed, missing-scope and foreign-owner fixtures. Permission to navigate does not prove permission to act. Preserve owner isolation on human [job reads](../../../apps/api/app/routers/jobs.py) and institutional file access. Outside institutional mode [may_bypass_file_ownership](../../../apps/api/app/security.py) has separate wildcard behavior. Keep these fixture profiles distinct. Mock all privileged operations and use synthetic files only.
- **Every row** inherits default, hover, active, focus-visible and disabled states on applicable controls, selected/current states on choices and navigation, keyboard order and activation, visible names, focus restoration on close, and reduced motion. Check long Thai filenames, Thai marks, mixed English and numerals in labels, errors and status messages. Pair each row with the following state sets and any row-specific exceptions.

| Set | Required states and acceptance |
| --- | --- |
| Read | Loading, populated, empty collection or missing resource, retrieval error and safe recovery. Include expired, unavailable and permission denied where scoped. No sensitive details in error UI. |
| Write | Incomplete, valid, validation warning, confirmation where provided, cancelled, busy/processing, success, error, denied and retry where safe. Prevent unintended duplicate work. |
| Intake | Read + Write. No implicit substitute for a missing file. Empty library, search miss, 0/1/2/many selected where permitted, wrong kind/count, duplicate, zero bytes, expired, upload failure and recovery. Check long names, first/last reorder limits, remove, count and exact reviewed IDs/order. |
| Job | Read + Write for supported actions. Queued, running, completed, failed and cancelled. Distinguish submit from completion. Verify refresh, recovery, denied/expired/missing output, download-time 410 and busy or failed download. |
| Gate | Route absent, unavailable tool or restricted action as defined by source. Validate guard failures separately from empty data. Preserve current flags. Use isolated fixtures for enabled-state designs, never activate tools for evidence. |

### How to expand a row into fixture cases · A01, A04, A05, A08, A09

For each route, slug or section below apply the matching role row, state sets and **all seven widths** in the review checklist. Add boundary checks for the CSS and interaction logic on that surface. Use deterministic identities, data, clock and network responses, including a held response for pending states. Preserve pre-existing secrets and documents outside all fixtures.

| Fixture family | Signed out / expired | Viewer | Operator | Admin | Super admin |
| --- | --- | --- | --- | --- | --- |
| P2, C9 | Pending, login or recovery | Session, no admin | Session, no admin | Session, admin redirect on C9 | Session, admin redirect on C9 |
| P3–P4, C1–C8 | P2, mid-action 401 | Own reads, denied file writes and job changes | Own reads and scoped writes, omit each required scope in turn | Scoped data and admin navigation | Same plus restricted navigation |
| C10 common sections | P2 | Denied | Denied | Section states | Section states |
| C10 users | P2 | Denied | Denied | Hidden link, direct denial | Section states with mock updates |
| Staged clients when route exists | Auth failure, no protected data | Read only where allowed, no job submit | Operation and read/write scope cases per variant | Wildcard, preserve owner checks | Wildcard, preserve owner checks |
| X and absent gated routes | 404 | 404 | 404 | 404 | 404 |

P1 inherits its host's roles. Write describes an action state, not a permission. [Files](../../../apps/api/app/routers/files.py) use `files:read` for retrieval and `files:write` for upload, retention and deletion. Jobs use `jobs:read` for retrieval and `jobs:manage` for cancel, retry and clearing, subject to operation checks. Apply denied states instead of privileged content for blocked roles. For an unmet route guard test absence before rendering any data. For existing routes test absent and present capability conditions independently of permission failures. For binary flags cover each failed guard in isolation and together, plus allowed forms via synthetic presentation fixtures. Include the four unlock/protect combinations, Manage none/one/mixed/all projections and withheld converter variants. Do not submit jobs from read-only, synchronous or unavailable paths. Keep generic framework failures distinct from denied operations.

### Original audit Revision 1 · §§3.2, 8 and 11

The component inventory below reconciles the lexical inventory with its render paths. The authenticated Production appendix dated 2026-12-21 supersedes the earlier login-only account. Its 48 recorded checks cover C1–C8 and C10, including six common admin sections, nine R1 intakes, four Legacy unavailable messages, five gated 404s, 17 staged headings and the T90 listing. The selected workspace was also observed. C9 and the restricted users section lack this authenticated sample. These are historical observations across 26/27 page templates. Deployed artifact identity remains unverified. No new Production activity is implied.

The responsive sample covered C1, C2, C4, C6, C10 overview, merge-pdf and staged edit-text at 320, 390, 768 and 1024px. The 28 checks compared scrollWidth with innerWidth. Repeat against documentElement.clientWidth and component bounds, particularly C4 at 768 and 1024px. Compare the reported 28px Explorer and 46–48px staged button minima using actual targets and spacing. These samples cannot certify contrast, clipping, Thai glyph coverage, zoom, keyboard access, state transitions or workflow success.

## Shared components and core pages

| ID · route or surface | Module and applicability | Existing test anchors and gaps |
| --- | --- | --- |
| P1 · form and action primitives | [components/ui](../../../apps/web/components/ui) contains Button (CVA default, outline, ghost, destructive × default, sm, lg, icon, Radix Slot via asChild), Input, NativeSelect and Textarea. Include native file, radio, checkbox, password, number and search controls, links and validation text. Test long disabled labels, keyboard focus, native picker and link semantics. | U158, S509, S1424, staged specs below. Gap for every variant, text scaling and focus contrast. |
| P2 · identity and login across core pages | RootLayout → PdfHubAuthProvider → PdfHubApp → LoginScreen in v3-ui. Read + Write for checking, 401, config failure, retry, institutional OIDC, LDAP, console session, return target, authenticated and sign-out. | S217–287. Gap for complete LDAP, return-target and session-expiry visuals. |
| P3 · shell, disclosure and notifications | V4AppShell, BrandGlyph, ToolIcon, v4-tool-icons, desktop sidebar, mobile navigation, account details/summary popover, admin link, refresh, logout, job count, desktop and mobile status. Read + Write. Check current route, long name and groups, open/closed state, announcements and safe-area clearance. | S217, U114–176, V144. Gap for keyboard dismissal, zoom and long account text. |
| P4 · drawer and confirmations | JobDrawer in v3-ui is a native dialog. Job + terminal-history clear, cancel, retry, download, Escape and focus return. Native confirm also guards file deletion, job actions and selected admin changes. Rejecting confirmation must avoid mutation. | U177, S335, S436, S1175, S1270–1359. Gap for drawer parity with detail, especially password-job retries. |
| C1 · `/` | V4Dashboard. Read + Write for counters, recent files, quick tools, drag/drop and picker. Selecting a file also renders DocumentWorkspace in place. | S288, S335, U129–157, U397, V54. |
| C2 · `/tools` | V4ToolExplorer, ToolDetailContent. Pilot cards or T90 search, categories, featured shortcuts, pagination, no matches, reset, selected `?tool=`, desktop details, advanced disclosure and mobile modal. Gate + history, reload and dialog close. | S288, S1763, S1785, V144. Gap for unknown IDs, page limits, dialog focus and crossing 760px while open. |
| C3 · `/tools/[slug]` | ToolFileIntake → TaskJourneyNav → DocumentWorkspace → dynamic ToolWorkspace → ToolPanel and Summary. Gate + Intake, back, valid or denied `?file=`, preview placeholder, page change, loading, success and error. Four visible steps combine submitting/processing. See individual slugs below. | S461–638, U354. Gap for every slug at every width. |
| C4 · `/files` | FilesScreen in v3-ui. Read + Write for server search, type, sorting, include expired, pagination, list/grid, upload, single/bulk selection, retention, deletion, download and detail. | S373–402, S452, S961, U197, V144. Gap for mutation failures and full keyboard selection. |
| C5 · `/files/[id]` | FileDetailScreen. Read, active PDF first-page preview, non-PDF metadata and compatible tool handoff. Invalid or expired input must never start a job. | S961–1011, V54. Gap for R1 follow-on links. |
| C6 · `/jobs` | MyJobsScreen. Read + Job status tabs, select, refresh and paging. Preserve `mine=true` even for admin. | S911–960, V144. |
| C7 · `/jobs/[id]` | JobDetailScreen. Job + polling, confirmed cancel, retry to new URL, protected password workflows, direct download and result link. | S639–706, S1175, S1477–1573. |
| C8 · `/jobs/[id]/result` | JobResultScreen. Job + original filename, optional manifest, individual parts, ZIP, manifest fallback and compatible chaining without reupload. | S707–910, S1360. Gap for R1 follow-on links. |
| C9 · `/admin/login` | LocalAdminLogin. Read + Write for config pending, unavailable local access, institutional SSO, invalid credentials, non-admin, redirect and session clear. | S413. Gap for negative and disabled login states. |
| C10 · `/admin` | AdminAreaNav, section deep links, unknown or missing section → overview, non-admin denial and recovery link. Gate + section matrix below. | S1012–1057. |
| X · error surfaces | Framework `notFound()` for unknown slugs, malformed file/job IDs, disabled staged entries and unmatched paths. No custom error or not-found page in app. Distinguish from in-page auth, permission, offline and expiry states. | S461, S661, S817, S985 and staged default-off cases. Gap for full framework error-page visuals. |

## Admin sections · C10

Apply Gate to each `/admin?section=` value. The six common areas require `identity.is_admin`. The seventh entry additionally requires `roles.includes("super_admin")`. Verify menu visibility and direct access independently. U299 covers five mobile areas and excludes diagnostics and users.

| section | Module and states | Test |
| --- | --- | --- |
| `overview` | AdminIdentityPanel + AdminOverviewScreen. Read, healthy, degraded, issue link, refresh failure and retry. | S421, S1058–1108, U299 |
| `jobs` | Queue metrics + AdminJobTriagePanel. Read, bounded filters, redacted rows, audit failure. No cross-user actions. | S1109–1174, U299 |
| `access` | AdminIdentityPanel + AdminPanel. Read + Write, own scopes, quota exemption vs zero, create/revoke key, policy confirmation, synthetic one-time display only. | S1202–1232, S1270, S1330, U299 |
| `storage` | Capacity/retention + AdminStorageHealthPanel. Read, manual dry-run, healthy, findings, denied, audit failure. No repair. | S1233–1269, U299 |
| `diagnostics` | Service checks in PdfHubApp + AdminPanel. Read, refresh, unavailable services, empty and populated audit. | S1012. Gap for degraded and mobile accessibility. |
| `integrations` | Integration strip + AdminPanel. Read + Write, Paperless and scanner availability, webhook failures, replay confirmation and safe feedback. | S1299, U299 |
| `users` | SuperAdminUsers. Read + Write, restricted table scroll, verified/unverified, suspended, invalid address, role selection, confirmation and denied updates. | Gap for browser cases. [Role tests](../../../apps/api/tests/test_super_admin_roles.py) cover backend constraints only. |

## C3 · tool intake and configuration

[tool-catalog.ts](../../../apps/web/app/components/tool-catalog.ts), [tool-staged-catalog.ts](../../../apps/web/app/components/tool-staged-catalog.ts) and [tool-input-rules.ts](../../../apps/web/app/components/tool-input-rules.ts) define the following cases. Apply **Gate + Intake + Job** per slug, except the two synchronous flows. Default input is one PDF. Check actual PDF preview in DocumentWorkspace, which uses the file kind independently of the intake hint. Preserve the ADR-0001 seam between tool settings/payload and shell callbacks.

For [legacy processing](../../../apps/api/app/routers/pdf.py) exercise the matching `pdf:` operation scope. The exceptions to slug spelling are merge-pdf → merge, split-rotate → split (including organize) or rotate, pdf-to-images → pdf-to-image, images-to-pdf → image-to-pdf, page-numbers → page-number, office-to-pdf → convert and pdf-stamp → stamp. The five opt-in slugs use the corresponding M08, M09, M18, M30 and M31 scopes below.

**R1** is the institutional allowlist. **Legacy** is additionally available outside R1. The last five slugs require the indicated `NEXT_PUBLIC_PDFHUB_<key>_ENABLED` build flag. Unknown or unbuilt slugs resolve to 404. A known excluded slug shows the institutional unavailable screen in PdfHubApp.

| `/tools/` slug | Gate · directory destination ID if any | Specific acceptance | Test |
| --- | --- | --- | --- |
| `ocr` | R1 | Thai + English OCR summary and submission | Gap |
| `merge-pdf` | R1 · M04 | ≥2 PDFs, ordered IDs, no implicit second input | S498, S509 |
| `split-rotate` | R1 · M10 | Thumbnail selection, reorder, rotation, invalid ranges, advanced disclosure. Separate M16_EXTRACT and M07_ZIP build gates inside this page | S403, S1686–1739 |
| `compress` | R1 · M02 | Single active PDF, once-only submission | S335, S541, S591 |
| `pdf-to-images` | R1 | Format, DPI and first/last page bounds | S726 result only. Gap for form |
| `images-to-pdf` | R1 | ≥1 supported image, order, fit, size and DPI | S554 |
| `watermark` | R1 · M21 | Mixed-script text, position, opacity, rotation and size | S311, S1360 |
| `page-numbers` | R1 · M19 | Format, start and placement. PDF font size belongs to the payload | Gap |
| `office-to-pdf` | R1 | One supported Office file, reachable review action, retry | S1424–1507, U354 |
| `pdfa` | Legacy | Archival conversion summary | Gap |
| `pdf-stamp` | Legacy | Exactly two PDFs, target vs stamp, position and scale | S617 |
| `signed-link` | Legacy | One eligible file of any type. Write instead of Job. `files:read` with explicit institutional denial. TTL, copy success/failure and clear ephemeral URL on change | Gap |
| `archive` | Legacy | Write instead of Job. [archive:paperless](../../../apps/api/app/routers/integrations.py), Paperless available/unavailable and safe success/error feedback | S587, S630 intake only |
| `unlock-pdf` | M08_UNLOCK | Password entry, clear sensitive data | Gap |
| `protect-pdf` | M09_PROTECT | Confirmation and validation, no password in feedback | Gap |
| `extract-images` | M18_EXTRACT | Embedded images vs page rendering | Gap |
| `grayscale-pdf` | M30_GRAYSCALE | Preserve original and distinguish copy | Gap |
| `header-and-footer` | M31_HEADER_FOOTER | Text, numbering and margins | Gap |

## C2 · directory and staged routes

[The directory](../../../apps/web/app/components/t90-directory-catalog.ts) projects 90 links, conditional on institutional mode and both `PDFHUB_T90_CODE_ROLLOUT_ENABLED` and `PDFHUB_T90_PRIVATE_PILOT_ENABLED`. Test the 33 M, 40 T and 17 F entries against their **actual** destinations. Five M entries use the R1 rows above. The other 85 use the table below. IDs on multi-tool routes are `?tool=` values except where mapped explicitly. `image-watermark` is an additional M21 path, separate from its directory link. A listed tool can still be unavailable.

Each [staged](../../../apps/web/app/staged) directory has a server `page.tsx` and a dedicated `Staged<module>Client`. Apply **Gate + Read + Write + Job** to each variant for session, loading, owner-filtered file selection, empty or expired inputs, invalid parameters, missing scopes, busy, warning, error, accepted submission and result handoff to C8. M20 uses Read and download only. Exercise valid and invalid `?file=` where applicable. Upload surfaces also need `files:write` for upload. Job workflows check `files:read`, `jobs:read` and the operation scope or wildcard. Use only synthetic role and file fixtures.

The two gate keys below mean `PDFHUB_STAGED_<web>_WEB_ENABLED` and `PDFHUB_<operation>_TOOLS_ENABLED`. Both must be true unless noted. Scope names omit `pdf:`. Test column is the filename between `t90-` and `.spec.ts`. Each suite includes or pairs with an off-state test. Enabled cases require separately authorized configurations and cover selected examples, leaving full variant, layout and accessibility coverage open.

| `/staged/` slug · module | Directory ID or variant | web / operation gate | Scope and specific states | Test |
| --- | --- | --- | --- | --- |
| `edit-text` · PdfTextEditor | M01 | PDF_EDIT / PDF_EDIT_TEXT | stamp, valid bounded replacements and unsupported glyphs | m01-text-editor |
| `document-assist` · DocumentAssist | M03→summary, M06→evidence | DOCUMENT_ASSIST / PDF_EXTRACTIVE_ASSIST | extract-text, question validation, bounded turn history and result links | m03-m06-document-assist |
| `translate` · Translation | M05 | TRANSLATION / PDF_TRANSLATION | extract-text, language pair, TXT vs PDF and bilingual layout | m05-translation |
| `split-zip` · SplitZip | M07 | SPLIT_ZIP / SPLIT_ZIP plus `PDFHUB_MULTI_OUTPUT_ARTIFACTS_ENABLED` | split, range limits, ZIP and parts | m07-split-zip-web |
| `pdf-access` · PdfAccess | M08→unlock-pdf, M09→protect-pdf | PDF_ACCESS / at least one of UNLOCK_PDF, PROTECT_PDF | unlock or protect per operation, transient passwords, validation and clearing | m08-m09-access |
| `geometry` · Geometry | M11, M28 | GEOMETRY / GEOMETRY | crop or resize, range and bounds, privacy warning | 1-5-default-off, 1-5-staged-ui |
| `signature` · VisualSignature + SignaturePad | M12 | SIGNATURE / PDF_IMAGE_OVERLAY | stamp and files:write, draw, reset, PNG alternative and placement. Visual signature only | m12-visual-signature |
| `document-data` · DocumentData | M13, M17, M27 | DOCUMENT / DOCUMENT_DATA | metadata for edit/remove, extract-text for M17, field selection and explicit clearing | 1-4c-default-off, 1-4c-staged-ui |
| `manage` · Manage | M14, M15, M16, M18, M22, M30, M31, M33 | MANAGE / per-tool selection below | No available operations, page-count failure, invalid selection and dynamic fields | manage-shared-web |
| `viewer` · PdfViewer | M20 | M20_VIEWER / web only | files:read, first/last page, resolution, preview failure and original download | m20-pdf-viewer |
| `image-watermark` · ImageWatermark | M21 alternative | IMAGE_WATERMARK / PDF_IMAGE_WATERMARK | watermark, distinct PDF and image, opacity | m21-image-watermark |
| `image-overlay` · ImageOverlay | M23 | IMAGE_OVERLAY / PDF_IMAGE_OVERLAY | stamp, upload or selection, image placement bounds | m23-image-overlay |
| `flatten` · VisualFlatten | M24 | M24_FLATTEN / PDF_FLATTEN_VISUAL | convert, visual flatten warning and source selection | m24-visual-flatten |
| `markup` · PdfMarkup | M25, M26, M29 | MARKUP / PDF_MARKUP | stamp, annotation, highlight, whiteout warning and geometry | m25-m26-m29-markup |
| `repair` · Repair | M32 | M32_REPAIR / PDF_REPAIR_STRUCTURE | convert, structural limitations and failed repair | m32-repair |
| `converters` · ToPdf | T01–T40 | TO_PDF / TO_PDF | image-to-pdf or convert by variant, type, suffix, upload, T21 page count and fileless T33 | 2-shared-converter |
| `exports` · FromPdf | F01–F17 | FROM_PDF / FROM_PDF | ocr for F01, pdfa for F11, pdf-to-image otherwise. Format limitations and output names | 3-shared-export |

- **Manage** filters each option after the web guard. Operation keys and scopes are M14 delete and M15 reorder (MANAGE_PAGE, split), M16 extract (EXTRACT_PAGES, split, ZIP gated by multi-output), M18 embedded images (EXTRACT_EMBEDDED_IMAGES, extract-images), M22 text (PDF_TEXT_OVERLAY, stamp), M30 grayscale (GRAYSCALE_PDF, grayscale), M31 headings (HEADER_FOOTER, header-footer), M33 form fields (PDF_FILLER, convert).
- **Converters** has 34 base variants plus six independently withheld ones. Additional `PDFHUB_<key>_DEV_ENABLED` keys are HEIF_NATIVE for T09/T25, DWG_NATIVE for T20, CHM_NATIVE for T30, URL_TO_PDF for T33 and WPS_NATIVE for T34. Preserve per-format restrictions in both staged `catalog.ts` files.

## Review and regression evidence required per applicable row

1. **A01, A05, A07** — Record the row, variant, role, state, exact head, fixture, engine, actual fonts and viewport with any comparison. Check 320, 390, 768, 1024, 1366, 1440 and 1649 CSS px, then each applicable boundary and its adjacent pixels. Current shell/global CSS includes 400, 580, 620, 650, 680, 700, 720, 740, 760, 800, 820, 900, 1020, 1050, 1120/1121 and 1210px, plus height 740px on intake. Include Tailwind `md` on users and staged 650, 680 or 700px as applicable.
2. **A02, A04, A06** — At normal size, 200% text resizing, browser zoom and WCAG text-spacing overrides check document overflow, local clipping, row collisions, obscured focus and fixed-action clearance. Distinguish intentional bounded table or document scrolling from whole-page overflow. Preserve the 17px body floor (U129), Candy 44×44 action target with documented exceptions, accessible names, text and focus contrast, keyboard paths, touch alternatives and announcements. U224 and U299 automated findings cover a subset of WCAG 2.2 AA. Manual and assistive-technology review remain necessary.
3. **A03, A08–A11** — Check semantic token use and document native exceptions. Retain U252 V3 network ceilings and V4 performance budgets on `/` and `/files`. Preserve existing smoke, integration, security, CI and review gates. Record skipped conditions explicitly. Review deterministic baseline changes with the owner before any migration.

Use the original source and login observations only for their recorded scope (A13–A14). Production identity, rollback and runtime acceptance require separate authorization and evidence (A12).

### Source findings to recheck during migration

- **UI-C1 · DS-08/11** — `tool-file-intake.tsx` presents four direct children for multi-select review inside `.v3RecentFile`, a three-column grid in `app-v3.css:356`. Dashboard rows also use this class with a V4 override. Localize the selection layout and test actual row geometry before changing the shared selector.
- **UI-B1/B2 · DS-01–06** — `layout.tsx` loads global, Tailwind theme/utilities, V3, T90 and V4 styles. Unlayered selectors can override layered utilities. Native fields and shared primitives coexist. Inspect computed dimensions, including Button's minimum height versus the small-size utility. AppHeader, HomeScreen and its InstitutionalT90Directory remain in source outside the current mounted V4 dashboard path. Keep compatibility code pending reachability and screenshot review.
- **UI-D1/D2 · DS-07/09/11** — FileDetailScreen and JobResultScreen derive follow-on links from `PDF_TOOLS` plus file eligibility, while the shell filters institutional tools. Check R1 handoff to unavailable destinations. JobDrawer offers retry by status while JobDetailScreen excludes password operations. These are presentation differences to test, without inferring any backend access change.
