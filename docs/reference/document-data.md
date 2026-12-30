# Document information and searchable text

**Role:** engine, API and intake acceptance contract. This is not current work status.
The three stages of the original delivery are preserved by exact SHA in the [source map](README.md).

| Operation | Supported subset | Explicit exclusions |
| --- | --- | --- |
| M13 Edit metadata | PDF Info title/author/subject/keywords; at most 4 fields, 512 characters each, Thai Unicode; null removes selected fields; reject unknown/control chars | Reject root/page XMP rather than make inconsistent Info/XMP |
| M17 Extract text | Searchable layers to UTF-8 text/plain; charset=utf-8, .txt, form-feed page delimiters, 1–1000 pages, 16 MiB decoded page data and 8 MiB total text | No OCR fallback, reading-order/table/hidden-text guarantees; explicit OCR-required on image-only, separate OS memory/time budget |
| M27 Remove metadata | Rebuild PDF, clear document Info/root/page XMP, collect orphan objects, reread and confirm supported metadata empty/missing; test raw orphan sentinel gone | Not redaction or full anonymization; annotations, PieceInfo, forms, attachments, signatures, JavaScript, other XMP, revision/content and pixels not certified removed |

All reject equal input/output paths and encrypted/corrupt sources; PDF writes adjacent
temporary + strict parse + atomic rename, preserve source bytes. See
`apps/api/app/services/pdf_document_data.py`. Original pypdf pin was 6.21.2;
current lock is authoritative.

## Delivery and authorization

Staged backend `PDFHUB_DOCUMENT_DATA_TOOLS_ENABLED` was OFF by default; when absent,
router is unmounted/OpenAPI absent; handlers recheck flag. The private Web route
`/staged/document-data` uses dynamic rendering, returns 404 without both backend flag
and `PDFHUB_STAGED_DOCUMENT_WEB_ENABLED`. Owner file library selection filters persisted
application/pdf, nonempty and unexpired; backend authority rechecks before enqueue and worker
execution. Explicit POST routes at `/api/v1/pdf/document-data/`: edit-metadata and remove-metadata
require `pdf:metadata`; extract-text requires `pdf:extract-text`.
Distinct static staged adapters, existing interactive/PDF queues, no arbitrary dispatch.
Retry requires new operation scope and current flag. TXT output follows FileRecord and
JobOutputArtifact, quota/AV, audit, journal, authenticated/signed download/expiry.
Foreign inputs rejected even for wildcard principals. Historical cross-owner wildcard
file-reader concern is **not** proof of comprehensive tenant isolation; review separate current
policy and tests. UI gives validation for omitted fields/scope, MIME, empty and expired files,
Thai/null field entries and actual operation-bound result link after 202.

## Independent acceptance boundaries

Engine tests check Thai round-trip, exact dictionary scope, sentinel removal (not full
secret scan), bounded extraction, corrupt/encrypted/same-path rejection. Real FastAPI/SQLAlchemy
authorization and local synchronous process_job tests used substitutes for Redis rate
limiter and malware service; validated owner TXT downloads, signed URL and foreign denial.
Do not equate substitutes with full live AV/storage. Fifth explicit isolated
`apps/api/tests/t90_stack_probe.py` scenario enables staged flag in disposable GH Actions
PG18/Valkey/RQ/SeaweedFS; actual Thai PDF submitted via authenticated opt-in API, actual worker,
persisted TXT object, immutable source, artifact relationship, owner download, foreign rejection,
signed URL. Distinct Playwright tests cover default 404, both flags scoped to one step,
owner/file selection, omitted fields and scope failures. Exact Core API, Web, CodeQL Python/JS,
Dependency Review and pinned images needed; prior non-default stacked base omitted CodeQL/
Dependency Review, so retargeted main for full comparison. Historical isolated probe is not
deployed browser evidence. Authenticated full Compose browser → worker → storage with AV,
quotas, expiry/cancel, Thai goldens, accessibility/mobile and load remains separate release evidence.
No operation/permission/toggle/deploy approval follows from this contract or old checklist.
