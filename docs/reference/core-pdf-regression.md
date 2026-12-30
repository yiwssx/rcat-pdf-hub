# Core PDF processing regression and page-selection contract

**Role:** acceptance specification for distinct core binary and authenticated API behaviors;
[historical exact sources](README.md) preserve the original development sequence.

| Tool | Required acceptance behavior |
| --- | --- |
| M04 Merge | Real qpdf, two PDFs / three differently sized pages; strict pypdf, exact order/labels/mixed MediaBox/source byte immutability; corrupt and password-protected input without authorization denied; pdf:merge missing 403 |
| M02 Compress | Actual Ghostscript, strict parse, unchanged page count/text/physical geometry and source SHA-256; no promise always smaller or visually lossless |
| M10 Rotate | Real qpdf exactly selected page(s), normalize -90° to 270°, unchanged others/text, reject invalid degrees and malformed/injected ranges before subprocess |
| M15 Rearrange | Real pypdf, repeated selections/order/per-page rotations, reject empty/out-of-bounds plans, original unchanged |
| M07/M14/M16 selection | Shared qpdf/pypdf split/organize adapters and pdf:split; one selected-pages PDF is not per-page ZIP; remove selected page by submitting retained pages, source never overwritten; block last-page deletion; reset local selection |

Bounded `apps/api/app/page_ranges.py` syntax guard for split/rotate before enqueue and
engine: reject malformed, zero, >100000 and overlong ranges, preserve descending 5-3,
z and commas. Typed UI range preflight uses authenticated actual page count, default 1-z,
reject out-of-range; visual organizer fails closed above its 1000-page API cap, may offer
basic numeric selection when count known; no stale previews or silent load errors.
Separate tool-specific M07 ZIP, M16 extraction and M14/M15 contracts remain explicit and
should not be conflated with the combined PDF selection behavior.

Real FastAPI DB/session checks authorization, owner, persisted MIME of each input before
enqueue; only external RQ dispatch replaced by test double. Disguised non-PDF 415,
foreign input/check job 403; valid own job 202. The binary probes deliberately skip absent
local qpdf/Ghostscript; pinned Core API image must actually execute them. Existing
Core API, PG/Valkey/S3, Gotenberg/Thai, Web/CodeQL/Dependency Review required.
Signed output/expiry, real authenticated Compose worker-storage download, cancellation,
Thai/desktop/mobile visual goldens, ordering, soak/load and rollback are separate
independent acceptance. No new operation, queue, feature-enable or merge/deploy authority.
