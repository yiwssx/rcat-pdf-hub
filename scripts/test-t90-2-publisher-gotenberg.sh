#!/usr/bin/env bash
# T90-2 real Microsoft Publisher import acceptance using pinned upstream fixture.
# This runs ONLY inside disposable CI Gotenberg on localhost; never prod networking.
set -euxo pipefail

port="$1"
work="$2"
test -n "$port"
test -d "$work"
command -v git >/dev/null
command -v pdftoppm >/dev/null

# Licensed upstream LibreOffice writerperfect/libmspub QA corpus. Immutable git
# revision and git blob object SHA protect against silent fixture substitution.
upstream_commit="fac2bcb8ce6c81bda79b624e000c293fcdf1e7e4"
fixture_sha="607a07ae2d362e4a1f6e779dfff88726fe74f910"
fixture_url="https://raw.githubusercontent.com/LibreOffice/core/$upstream_commit/writerperfect/qa/unit/data/draw/libmspub/pass/fdo59355-1.pub"
fixture="$work/fdo59355-1.pub"

curl --fail --silent --show-error --location --retry 3 --max-time 45 \
  --proto '=https' --proto-redir '=https' "$fixture_url" -o "$fixture"
test "$(git hash-object "$fixture")" = "$fixture_sha"
test "$(wc -c < "$fixture")" -eq 10752
test "$(head -c 8 "$fixture" | od -An -tx1 | tr -d ' \n')" = "d0cf11e0a1b11ae1"

# Validate the exact upstream binary through the same stdlib-only OLE preflight
# the application applies during upload and worker execution.
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHONPATH="$repo_root/apps/api" python3 - "$fixture" <<'PY'
from pathlib import Path
import sys
from app.services.to_pdf_publisher import validate_publisher_ole
names = validate_publisher_ole(Path(sys.argv[1]))
print("PASS: real Publisher CFB bounded header and streams:", names)
PY

sha_before="$(sha256sum "$fixture" | cut -d' ' -f1)"
curl --fail --silent --show-error --max-time 100 \
  -F "files=@$fixture;filename=fdo59355-1.pub;type=application/octet-stream" \
  "http://127.0.0.1:$port/forms/libreoffice/convert" > "$work/publisher.pdf"

test "$(head -c 5 "$work/publisher.pdf")" = "%PDF-"
pdfinfo "$work/publisher.pdf" > "$work/pub-info.txt"
pdftotext -enc UTF-8 "$work/publisher.pdf" "$work/pub-text.txt"
pdftoppm -f 1 -l 2 -scale-to 450 -gray \
  "$work/publisher.pdf" "$work/pub-preview"
python3 - "$work/publisher.pdf" "$work/pub-info.txt" \
  "$work/pub-preview-1.pgm" "$work/pub-preview-2.pgm" <<'PY'
from pathlib import Path
import re
import sys
pdf, info, page1, page2 = map(Path, sys.argv[1:])
metadata = info.read_text(encoding="utf-8")
pages = re.search(r"^Pages:\s*(\d+)$", metadata, re.M)
size = re.search(r"^Page size:\s*([\d.]+) x ([\d.]+) pts", metadata, re.M)
if not pages or not size:
    raise SystemExit("Publisher: converter returned unreadable PDF metadata")
width, height = map(float, size.groups())
if (int(pages.group(1)) != 2
        or abs(width - 595.28) > 3 or abs(height - 841.89) > 3
        or pdf.stat().st_size <= 1000):
    raise SystemExit(f"Publisher: unexpected PDF result: {metadata}")
# Rendered first page must contain meaningful nonwhite pixels. This detects
# format misclassification that technically yields a blank/empty PDF.
blank_pages = []
for page_no, pgm in enumerate((page1, page2), start=1):
    data = pgm.read_bytes()
    if not data.startswith(b"P5\n"):
        raise SystemExit(f"Publisher: Poppler failed to rasterize page {page_no}")
    header_end = data.find(b"\n255\n")
    if header_end < 0:
        raise SystemExit(f"Publisher: page {page_no} has invalid raster preview header")
    pixels = data[header_end + 5:]
    if len(pixels) < 3000:
        raise SystemExit(f"Publisher: page {page_no} rendered incomplete raster")
    foreground = sum(pixel < 240 for pixel in pixels)
    if foreground < 100:
        blank_pages.append(page_no)
        print(f"T21_PAGE_OBSERVATION page={page_no} visibly_blank=true "
              f"note=source-layout-comparison-pending")
    else:
        print(f"T21_PAGE_OBSERVATION page={page_no} visibly_blank=false "
              f"dark_pixels={foreground}")
if 1 in blank_pages:
    raise SystemExit("Publisher: confirmed first page of source fixture rendered blank")
# A genuinely blank second source page can be intentional. Without a
# reference raster of the original Publisher document, FAILing all conversion
# tests or claiming full fidelity would both be unjustified. Track it honestly.
print(f"T21_PAGE_INVENTORY rasterized=2 blank_pages="
      f"{','.join(map(str, blank_pages)) or 'none'} "
      f"source_visual_reference=pending")
print(f"PASS: pinned real LibreOffice .pub: 2 A4 PDF pages, "
      f"first page nonblank, both pages rasterizable, visual fidelity UNVERIFIED")
PY
test "$(sha256sum "$fixture" | cut -d' ' -f1)" = "$sha_before"

# Generate machine-readable, public-fixture-only provenance on stdout; never
# upload original institutional documents or claim a T90-5 release.
# Two pages and page-1 raster were checked above. This records precisely that
# narrow claim, not full Thai font/layout fidelity or an authenticated job.
output_sha="$(sha256sum "$work/publisher.pdf" | cut -d' ' -f1)"
test "${#output_sha}" -eq 64
printf 'T90_2_T21_REAL_PUBLISHER_EVIDENCE source_sha256=%s output_sha256=%s pages=2 pages_rasterized=2 first_page_nonblank=true page2_source_visual_reference=pending original_unchanged=true corpus=LibreOffice-writerperfect-fdo59355-1.pub\n' \
  "$sha_before" "$output_sha"


# Independent second authentic source: Apache POI Sample.pub + its human-authored
# Sample.txt contains explicit text for BOTH pages. Unlike the LibreOffice
# fdo59355 fixture above, a page-two source reference is available here.
poi_commit="cdcdcf1833beb8483229be5989db1ee3b98232c2"
poi_blob="b870168319048c9e8631c2338eb937e6f8f62b5b"
poi_source="$work/apache-poi-Sample.pub"
curl --fail --silent --show-error --location --retry 3 --max-time 60 \
  --proto '=https' --proto-redir '=https' \
  "https://raw.githubusercontent.com/apache/poi/$poi_commit/test-data/publisher/Sample.pub" \
  -o "$poi_source"
test "$(git hash-object "$poi_source")" = "$poi_blob"
PYTHONPATH="$repo_root/apps/api" python3 - "$poi_source" <<'PY'
from pathlib import Path
import sys
from app.services.to_pdf_publisher import validate_publisher_ole
names = validate_publisher_ole(Path(sys.argv[1]))
assert len(names) >= 2, "No Publisher document streams"
print("T21: authentic Apache POI Publisher v3 CFB source accepted")
PY
poi_before="$(sha256sum "$poi_source" | cut -d' ' -f1)"
curl --fail --silent --show-error --max-time 100 \
  -F "files=@$poi_source;filename=Sample.pub;type=application/octet-stream" \
  "http://127.0.0.1:$port/forms/libreoffice/convert" > "$work/apache-poi.pdf"
test "$(head -c 5 "$work/apache-poi.pdf")" = "%PDF-"
pdfinfo "$work/apache-poi.pdf" > "$work/apache-poi.info"
pdftotext -f 1 -l 1 -enc UTF-8 "$work/apache-poi.pdf" "$work/apache-poi-1.txt"
pdftotext -f 2 -l 2 -enc UTF-8 "$work/apache-poi.pdf" "$work/apache-poi-2.txt"
pdftoppm -f 1 -l 2 -scale-to 450 -gray "$work/apache-poi.pdf" "$work/apache-poi-page"
python3 - "$work/apache-poi.info" "$work/apache-poi-1.txt" \
  "$work/apache-poi-2.txt" "$work/apache-poi-page-1.pgm" \
  "$work/apache-poi-page-2.pgm" <<'PY'
from pathlib import Path
import re
import sys
meta, p1, p2, image1, image2 = map(Path, sys.argv[1:])
pages = re.search(r"^Pages:\s*(\d+)$", meta.read_text("utf-8"), re.M)
if pages is None or int(pages.group(1)) != 2:
    raise SystemExit("T21: Apache POI Publisher source should yield two pages")
first = " ".join(p1.read_text("utf-8").split()).lower()
second = " ".join(p2.read_text("utf-8").split()).lower()
# Exact cross-implementation content reference: apache/poi
# test-data/publisher/Sample.txt, same pinned commit as Sample.pub.
for no, actual, fragment in (
    (1, first, "this is some text on the first page"),
    (2, second, "this is the second page"),
    (2, second, "this text is on page two"),
):
    if fragment not in actual:
        raise SystemExit(f"T21: upstream reference absent on page {no}: {fragment!r}")
for no, pgm in enumerate((image1, image2), 1):
    data = pgm.read_bytes()
    pos = data.find(b"\n255\n")
    if not data.startswith(b"P5\n") or pos < 0 or len(data[pos+5:]) < 3000:
        raise SystemExit(f"T21: missing page {no} raster")
    if sum(px < 240 for px in data[pos+5:]) < 100:
        raise SystemExit(f"T21: page {no} visibly blank despite source reference")
    print(f"T21_SOURCE_TO_OUTPUT page={no} original_text=preserved raster=nonblank")
PY
test "$(sha256sum "$poi_source" | cut -d' ' -f1)" = "$poi_before"
printf 'T21_PUBLISHER_POI_EVIDENCE source_sha256=%s output_sha256=%s pages=2 source_reference=Apache-POI-Sample.txt page2_text_preserved=true both_pages_nonblank=true immutable_source=true\n' \
  "$poi_before" "$(sha256sum "$work/apache-poi.pdf" | cut -d' ' -f1)"

# Publisher-authored fixture with independently exported original page data.
# FuncularLabs/pubsmith (MIT), exact public source and companion truth.
pubsmith_commit="0ccdf27fc3f381f0897515e226ea485165c699b2"
pubsmith_base="https://raw.githubusercontent.com/FuncularLabs/pubsmith/$pubsmith_commit/tests/fixtures/pub"
three="$work/pages__three-rect-p3.pub"
truth="$work/publisher-original-pages.json"
for pair in "pages__three-rect-p3.pub:$three" "truth/pages__three-rect-p3.json:$truth"; do
  curl --fail --silent --show-error --location --retry 3 --max-time 60 \
    --proto '=https' --proto-redir '=https' "$pubsmith_base/${pair%%:*}" -o "${pair#*:}"
done
three_sha="3c15cd70034b50a63831a2d248acc9d06621f241c494439d8a07a233e5556459"
printf '%s  %s\n' "$three_sha" "$three" | sha256sum -c
printf '%s  %s\n' 6ae699251f122eb9a033bf45d7831196baf5b5c3da6e2fee5e0bda151f43e731 "$truth" | sha256sum -c
expected="$(python3 - "$truth" <<'PY'
import json, sys
with open(sys.argv[1], encoding="utf-8") as source:
    pages = json.load(source)["pages"]
assert len(pages) == 3 and [bool(p["elements"]) for p in pages] == [True, False, True]
print(len(pages))
PY
)"
three_pdf="$work/publisher-three-original.pdf"
curl --fail --silent --show-error --max-time 100 \
  -F "files=@$three;filename=document.pub;type=application/octet-stream" \
  "http://127.0.0.1:$port/forms/libreoffice/convert" > "$three_pdf"
test "$(sha256sum "$three" | cut -d' ' -f1)" = "$three_sha"
actual="$(LC_ALL=C pdfinfo "$three_pdf" | awk '/^Pages:/ {print $2}')"
test "$actual" = 2 || test "$actual" = 3
printf 'T21_PINNED_NATIVE_GOTENBERG original_pages=%s output_pages=%s source_sha256=%s output_sha256=%s\n' \
  "$expected" "$actual" "$three_sha" "$(sha256sum "$three_pdf" | cut -d' ' -f1)"

# Lean CI reuses its canonical API image when the PR also builds the backend;
# this tests both real converter outputs against the actual application guard.
api_qa_image="rcat-pdf-hub-api-lean:ci"
if docker image inspect "$api_qa_image" >/dev/null 2>&1; then
  proof="$(mktemp -d "$work/t21-api-proof.XXXXXXXX")"
  chmod 0755 "$proof"
  install -m 0644 "$three" "$three_pdf" "$work/apache-poi.pdf" "$proof/"
  docker run --rm -i --network none -e PYTHONPATH=/repo/apps/api \
    -v "$repo_root:/repo:ro" -v "$proof:/evidence:ro" "$api_qa_image" \
    python - "$expected" "$actual" <<'PY'
from pathlib import Path
import sys
from app.services.to_pdf_publisher import validate_publisher_ole, validate_publisher_pdf_pages

root = Path("/evidence")
expected, actual = map(int, sys.argv[1:])
validate_publisher_ole(root / "pages__three-rect-p3.pub")
assert validate_publisher_pdf_pages((root / "apache-poi.pdf").read_bytes(), expected_pages=2) == (1, 2)
try:
    validate_publisher_pdf_pages((root / "publisher-three-original.pdf").read_bytes(), expected_pages=expected)
except ValueError as exc:
    required = "expected 3, received 2" if actual == 2 else "page 2 rendered blank"
    assert required in str(exc), str(exc)
    print(f"T21_GUARD_RESULT positive_control=PASS unsafe_output=REJECTED reason={exc}")
else:
    raise SystemExit("T21 delivered output that did not preserve the supported source subset")
PY
else
  echo "T21_GUARD_RESULT skipped: API image not built for this run; native converter evidence above"
fi
