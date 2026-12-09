"""Native R1 OCR must produce a readable text layer from scanned pages."""
import shutil
import subprocess
import unicodedata
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader

from app.services import pdf_tools


@pytest.mark.parametrize(
    ("language", "font_name", "text"),
    [
        ("eng", "NotoSans-Regular.ttf", "SCHOOL FORM"),
        ("tha", "NotoSansThai-Regular.ttf", "ภาษาไทยทดสอบเอกสาร"),
    ],
)
def test_r1_ocr_makes_a_scan_searchable(tmp_path: Path, language: str, font_name: str, text: str):
    if not all(shutil.which(binary) for binary in ("ocrmypdf", "tesseract")):
        pytest.skip("native OCR tools are installed in the pinned API image")
    available = subprocess.check_output(["tesseract", "--list-langs"], text=True).splitlines()
    if language not in available[1:]:
        pytest.skip(f"{language} is installed in the pinned API image")
    font_path = Path("/usr/share/fonts/truetype/noto") / font_name
    if not font_path.is_file():
        pytest.skip("Noto fonts are installed in the pinned API image")

    source = tmp_path / "scan.pdf"
    result = tmp_path / "searchable.pdf"
    font = ImageFont.truetype(str(font_path), 86)
    with Image.new("RGB", (1500, 520), "white") as scan:
        ImageDraw.Draw(scan).text((95, 175), text, fill="black", font=font)
        scan.save(source, "PDF", resolution=200)
    assert not PdfReader(source, strict=True).pages[0].extract_text().strip()
    original = source.read_bytes()

    pdf_tools.ocr(source, result, languages=language, deskew=False, rotate_pages=False)

    with result.open("rb") as stream:
        pages = PdfReader(stream, strict=True).pages
        assert len(pages) == 1
        found = "".join(unicodedata.normalize("NFC", pages[0].extract_text()).split())
    assert "".join(text.split()) in found
    assert source.read_bytes() == original
