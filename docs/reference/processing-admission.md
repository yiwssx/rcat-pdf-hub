# Processing architecture and input admission

**Role:** technical specification and safety boundary, not a task tracker or release authorization.
Use the actual current source, tests and GitHub Issues for scope and status. Historical design
checkpoints are identified in the [source map](README.md). The frozen development scope
[#172](https://github.com/yiwssx/rcat-pdf-hub/issues/172) is closed; do not reopen it based on its old Draft language.
Use [ADR-0006](../adr/0006-t90-central-tool-registry.md) and the [tool registry](../../contracts/pdf-tools.v1.json)
for canonical IDs, formats and capability definitions, not as a dynamic executable registry.

## Registry and executable boundary

The foundation established precisely 90 named tools: 33 Manage, 40 to-PDF, 17 from-PDF.
The original 13 legacy operations were merge, organize, split, rotate, compress, ocr, pdfa,
office-to-pdf, watermark, page-numbers, stamp, images-to-pdf and pdf-to-images. That was a
foundation baseline, **not** a limit on later reviewed tool expansion. Each new operation must
have an explicit implementation, validated MIME and typed parameters, reviewed scope and queue,
bounded engine adapter and binary output tests. No client-supplied callable, dynamic imports,
arbitrary eval or permission derived from registry metadata. Keep dispatch adapters, API scopes
and supported queue operations in parity for the applicable runtime; preserve compatible legacy
argument order/defaults and the worker's legacy `pdf_tools` alias where callers require it.

Reject unknown operations, non-object parameters and invalid file counts before dispatch;
legacy example bounds were merge 2–50, stamp 2 and image-to-PDF 1–100. A client route or
planning entry alone is not an implemented tool. Verify the source-signature aware API route,
queue/adapter, actual binary output, ownership-safe download and regression evidence.
Only independently accepted and authorized release evidence counts as RELEASED, not CI/merge,
planning completeness or one shared engine's existence. The dated
[engineering inventory](../evidence/tool-engineering-capability-inventory.md) records the broader
later source capability snapshot, not live certification.

The Worker owns lifecycle, scanner, quotas, live lease/heartbeat, S3 compensation, audit,
FileRecord and secure manifest commit. API checks owner, upload signatures and expiry; see
[job artifact and recovery specification](job-artifact-integrity.md).
Do not change existing operation semantics, Thai Office integration, UI ownership, queue
names or authorization merely to extend a catalog.

## Input security

| Hazard | Required admission guard | Residual acceptance |
| --- | --- | --- |
| Misleading filename/extension | Persist normalized server MIME; PDF-only queues require persisted PDF MIME, not display suffix; known Office and image MIME allowlists | Repair/reupload legacy corrupt MIME, not filename override |
| Spoofed OOXML | Require `[Content_Types].xml` and actual format main part (`word/document.xml`, `xl/workbook.xml`, `ppt/presentation.xml`) | Not a full OPC validator |
| Archive traversal / aliases | Reject unsafe paths, case-insensitive duplicate names, absolute paths, symlinks, special Unix types, encrypted entries, uncommon compression | Sandbox actual converters regardless |
| ZIP bomb | Reject >2,048 entries, >64 MiB per entry, >256 MiB aggregate declared unpacked input, >1,000:1 expansion with 1 KiB compressed-size grace; ODF mimetype >256 B rejected before reading | Declared sizes cannot replace engine time/memory limits |
| Active payload | Reject vbaProject.bin and ActiveX in macro-free OOXML; retain AV scanner | Not a complete malware or macro parser |
| PDF polyglot | Retain PDF magic check and AV scanner plus normalized MIME queue guards | Parser validation, encrypted-file policy and qpdf resource isolation are distinct |
| SSRF and external XML/HTML relationships | No unsolicited remote fetch, embedded scripts or private-network access; separate reviewed egress/DNS-rebinding protection and XXE-disabled parsers | Native and URL paths require stricter contracts, license and host evidence |

Central-directory preflight does not extract archives; only bounded ODF mimetype is read.
Legacy OLE (.doc/.xls/.ppt) and RTF retain header validation; PNG/JPEG/WebP/TIFF/BMP retain
existing signature rules. Keep all uploaded files owner-scoped, scanned, quota-bound, and
fail closed for encrypted or unsupported inputs. Do not represent whiteout as secure redaction
or visual signatures as cryptographically signed documents.

Regression anchors: `apps/api/app/filetypes.py`, `app.operation_adapters`,
`apps/api/tests/test_t90_input_security.py`, `scripts/validate-t90-phase-zero.py`.
Native/OCR/Office engine security and proprietary licensing are addressed separately; see
[the existing native isolation contract](../convert/native-sandbox-contract.md)
and [host egress runbook](../workstreams/t90-2-url-fetcher-egress.md).

## Acceptance boundary

New feature scopes need independent technical review, reviewed supported/unsupported subsets,
authenticated Compose end-to-end checks, Thai PDF and Office goldens, visual fidelity,
retention/expiry/cancellation, quotas, large-file performance, rollback and security evidence.
The foundation engineering checkpoint was deliberately narrower than merge, deployment or
90 independent releases. The associated migration/recovery proof is documented in
[migration and recovery validation](migration-and-recovery-validation.md).
Production migration, feature enablement, data cleanup and runtime changes require independent
authorization. Check the current source and applicable Issue; historical prerequisites and
pending checkboxes are not a live backlog.
