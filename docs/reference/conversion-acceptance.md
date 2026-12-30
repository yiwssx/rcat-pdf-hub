# Conversion format acceptance and evidence

**Role:** acceptance contract, not active delivery ledger. The closed development issue
[#172](https://github.com/yiwssx/rcat-pdf-hub/issues/172) and closed duplicate
[#237](https://github.com/yiwssx/rcat-pdf-hub/issues/237) must not be reopened because dated
records say OPEN. Independent QA is separately scoped in [#262](https://github.com/yiwssx/rcat-pdf-hub/issues/262)
and [#308](https://github.com/yiwssx/rcat-pdf-hub/issues/308); do not infer completion from closure.
Consult the actual [tool registry](../../contracts/pdf-tools.v1.json), per-format implementation,
and current release configuration, not old tier/count labels. The dated source evidence is
in the [source map](README.md).

## Per-format scope and shared requirements

The following table preserves the original restricted-format decision boundaries at the
2026-10-29 checkpoint, **not present-day runtime flags or capability limits**. Later reviewed
engine contracts and source supersede specific early limitations; absence of an old route
is not proof that a later route is missing. Canonical format IDs remain traceable.

| Tool | Format | Earlier explicit route/subset | Fidelity or security requirement at decision |
| --- | --- | --- | --- |
| T01 | Word (.doc) | `doc-to-pdf` | OLE legacy format validation limited to signature |
| T02 | JPG | `jpg-to-pdf`, `jpeg-to-pdf` | raster size and color fidelity |
| T03 | PNG | `png-to-pdf` | transparency and color fidelity |
| T04 | EPUB | `epub-to-pdf` | XHTML spine plus bounded local PNG/JPEG/WebP/GIF illustration draft on development branch; no CSS/original pagination, remote fetch, DRM, or completed acceptance |
| T05 | DOCX | `docx-to-pdf` | OOXML fonts, charts and tables |
| T06 | Excel | `xls-to-pdf`, `xlsx-to-pdf`, `ods-to-pdf` | workbook print areas and formula/cache semantics |
| T07 | PPT | `ppt-to-pdf` | slide aspect, animations lost and embedded fonts |
| T08 | PPTX | `pptx-to-pdf`, `odp-to-pdf` | slides and embedded font fidelity |
| T09 | HEIC | — | licensed bounded HEIF image codec absent |
| T10 | HTML | `html-to-pdf` | staged sanitized content-only, styling and assets intentionally omitted |
| T11 | DjVu | `djvu-to-pdf` | 1-page self-contained DJVU IFF (no multipage/INCL) with patched Debian DjVuLibre; native subprocess CPU/AS/FSIZE/no-file limits, 20s timeout; raster-only PDF, not searchable text or full fidelity |
| T12 | Pages | `pages-to-pdf` | Pages4 XML and Pages5 IWA ZIP full-document importer via LibreOffice/libetonyek; preview-only rejected, modern variants/fidelity unverified |
| T13 | TIFF | `tiff-to-pdf` | multi-frame image fidelity |
| T14 | TXT | `txt-to-pdf` | UTF-8 Thai text and page wrapping |
| T15 | ODT | `odt-to-pdf` | OpenDocument fonts and page layout |
| T16 | SVG | `svg-to-pdf` | allowlisted vector/text geometry only; no gradients, CSS, image assets, transforms or fonts |
| T17 | CSV | `csv-to-pdf` | UTF-8 rows, wide tables and print scaling |
| T18 | RTF | `rtf-to-pdf` | legacy RTF parser and font fidelity |
| T19 | MOBI | `mobi-to-pdf` | restricted DRM-free, classic UTF-8 MOBI4–6 BOOKMOBI, compression 1 or bounded PalmDOC compression 2; *text transcript only*; rejects rich HTML/images/CSS/DRM/KF8/HUFF |
| T20 | DWG | — | CAD binary licensing, layers and model scale |
| T21 | PUB | `pub-to-pdf` | Strict size/CFB v3 FAT-directory preflight; pinned real Gotenberg/libmspub Publisher sample yields 2 A4 pages (page 1 nonblank, page 2 visibly blank; original source page-2 reference pending); arbitrary Publisher page/font fidelity unverified |
| T22 | XPS | `xps-to-pdf` | Restricted ZIP/XML Glyphs Unicode-only **text transcription** onto A4; rejects images/vectors; original XPS page geometry/fonts not preserved |
| T23 | XML | `xml-to-pdf` | staged plain source-listing only; no XSLT or document styling |
| T24 | WebP | `webp-to-pdf` | animation and alpha fidelity |
| T25 | HEIF | — | licensed bounded HEIF codec absent |
| T26 | JFIF | `jfif-to-pdf` | JPEG/JFIF signature and color accuracy |
| T27 | GIF | `gif-to-pdf` | multi-frame animation page policy |
| T28 | BMP | `bmp-to-pdf` | raster encoding and color |
| T29 | HWP | `hwp-to-pdf` | HWP3/97 exact magic and password/protection rejection, Korean text A4 native LibreOffice; HWP5/HWPX excluded |
| T30 | CHM | — | CHM extraction sandbox and HTML cross-links |
| T31 | FB2 | `fb2-to-pdf` | FictionBook body, coverpage and bounded referenced bitmap draft on development branch; visual fidelity and acceptance pending |
| T32 | ZIP | `zip-to-pdf` | staged images-only; other ZIP contents deliberately rejected |
| T33 | URL | — | SSRF, DNS rebinding and egress infrastructure unavailable |
| T34 | WPS | — | proprietary WPS/Kingsoft parser and licensing |
| T35 | EML | `eml-to-pdf` | staged plain-text email only; rich HTML/attachments excluded |
| T36 | Markdown | `md-to-pdf` | CommonMark safe subset, remote content forbidden |
| T37 | DXF | `dxf-to-pdf` | restrictive ASCII ENTITIES LINE/CIRCLE 2D only; no XREF/BLOCK/text/units/color/layer fidelity |
| T38 | CBZ | `cbz-to-pdf` | images-only safe comic archive, page order |
| T39 | AI | `ai-to-pdf` | PDF-compatible Illustrator file subset only; strict PDF parse+rewrite, no actions/annotations/encryption; native PostScript/EPS .ai rejected |
| T40 | CBR | `cbr-to-pdf` | Only uncompressed RAR4 STORE single-volume image entries, verified CRC & bounds; RAR5, compressed/encrypted/split RAR excluded |

Verification needs actual authenticated API → queue → worker → owner-scoped signed
download, source MIME/signature checks, owner/expiry at upload and worker, quotas,
cancellation, AV, immutable input SHA, bounded output size/hash, strict PDF parse,
page count/order/geometry, extracted text/image and failure cases. No arbitrary shell,
external relationship or document-content execution. Use reference source goldens,
licensed Sarabun/Noto Sans Thai **inside pinned converter**, grapheme shaping/spacing,
no missing/cut-off glyphs, actual workbook formula/cache/print areas and slide layouts.
Preserve explicit restricted decoder subsets, egress/DNS-rebinding safeguards, no
automatic extraction of untrusted archives, and mandatory sandbox/codec rights review.
See [native contract](../convert/native-sandbox-contract.md),
[host egress](../workstreams/t90-2-url-fetcher-egress.md) and independent tool contracts.

## Source and output provenance

Keep rights-cleared real originals and resulting PDF off Git and public storage in
a dedicated authorized local QA directory. Do not expose private documents, student
records or package secrets in public CI. Manifest fields schema_version=1, tool_id,
cases each unique case_id, source and output paths, actual lowercase 64-hex SHA-256 for
each. Example paths below are placeholders, not evidence.

```sh
sha256sum /opt/rcat-pdfhub-qa/publisher-example.pub /opt/rcat-pdfhub-qa/publisher-example.pdf
python3 scripts/t90_2_fixture_audit.py /opt/rcat-pdfhub-qa/publisher-manifest.json \
  --fixtures-root /opt/rcat-pdfhub-qa \
  > /opt/rcat-pdfhub-qa/publisher-provenance-report.json
```

The stdlib audit rejects hashes/path parents/symlinks/duplicates/wrong tool ID/oversize/
same input-output and wrong PDF header/EOF. PROVENANCE_ONLY, no fetch/unpack/execute,
no ledger mutation. Page count, visual, isolation and owner verification are independently
required; see [hashed report contract](hashed-qa-report-contract.md).
Valid source means actual engine version and source rights, not generated or mislabeled
file presented as authentic original. Distinguish engineering code, STAGED, independently
VERIFIED and RELEASED; never bulk-promote 40 tools. Approval to deploy source behind flags
does not prove per-format fidelity.

## Native format boundaries and evidence

| Tool | Distinct acceptance requirement |
| --- | --- |
| T09 HEIC | Actual phone/camera source, patched licensed libheif, orientation/ICC/all-frame proof |
| T25 HEIF | Genuine external variants, alpha/depth fidelity, raster comparison |
| T20 DWG | Rights-cleared authentic DWG generations, layers, fonts, units and scale; DXF not DWG |
| T30 CHM | Genuine CHM/LZX charset/navigation/TOC malformed cases, no-network extraction/AV |
| T33 URL | Verified RCAT target firewall/egress, private endpoint/DNS rebinding/redirect/rate limits |
| T34 WPS | Authentic Microsoft Works generations and source layout/font/nonblank pages; Kingsoft WPS not Works |

Historical 2026-11-01 isolated QA demonstrated exact-blob native_output_guard.py
and url_html_boundary.py 24 pytest passes, local namespace/network and generated two
640x480 HEIF roundtrip (RGB MAE=0), two-page standalone ReportLab PDF, not an actual
RCAT worker. Local libheif 1.19.8 failed minimum 1.23.7, no HEVC encoder, native bwrap,
dwgread, wps2odt or Docker. Later evidence includes actual no-network native Docker
external HEIC and generated HEIF at [run 41424284804](https://github.com/yiwssx/rcat-pdf-hub/actions/runs/41424284804);
not phone-camera goldens. Subsequent reviewed source work is recorded in
[engineering inventory](../evidence/tool-engineering-capability-inventory.md), not inferred here.

The 2026-11-01 mount hardening binds source RO and output RW before child-private /tmp,
exposes only /app/app, /opt/venv and explicit optional codec/CAD runtimes RO, shared /usr.
Read-only host preflight `scripts/t90-2-host-runtime-preflight.sh` and self-test
`python -m app.services.t90_2_sandbox_selftest` in reviewed staging worker-heavy validate
actual argv/boundaries, no /data, NAS, .env, other /opt, host secrets or external TCP.
Neither command grants approval or full format acceptance; historical static eight facts
matched but new mount tests were not executed at that checkpoint. Exact old output/test
evidence remains immutable.

For Publisher, retain the dedicated [real-source evidence contract](../evidence/publisher-source-proof.md):
ambiguous LibreOffice fixture blank page is still fail closed; independently referenced
Apache POI pages later supported a bounded source claim, not universal fidelity.

## Release and QA boundaries

Exact reviewed source and applicable Core API, Web, CodeQL, Dependency Review plus
native isolation workflow; actual tests and not skipped. Preserve separate no-egress
native code, audited URL-only egress, institutional actual user/owner and host
constraints. Keep potentially dangerous/proprietary formats distinct and fail closed.
Smoke tests for pinned Gotenberg Thai A4 Chromium and seven actual LibreOffice synthetic
formats (DOCX/XLSX/PPTX/ODT/ODS/ODP/RTF) validate strict PDF, dimensions, count, extracted
Thai/numbers/order, embedded Thai font and source hashes, not real document geometry or
full institutional font fidelity. Observed ODS column clipping and Loma font substitution
are not permission to lower visual acceptance. Preserve A4 CSS preferCssPageSize=true in
bounded static HTML rendering. For exact original 2026-10-29 through 2026-11-02 version
pins, fixture hashes, format-specific decoder bounds and dated evidence, consult the
immutable ledger and test report links in the source map; later matching source and actual
run supersede their earlier status. No rollout, permission or changes to release gates.
