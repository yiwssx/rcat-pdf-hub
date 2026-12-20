import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas

from app.services import pdf_tools


def _make_pdf(path: Path, text: str = "base", pages: int = 2, size=(595, 842)) -> None:
    c = canvas.Canvas(str(path), pagesize=size)
    for index in range(pages):
        c.drawString(72, 760, f"{text}-{index + 1}")
        c.showPage()
    c.save()


def test_watermark_and_page_numbers(tmp_path: Path):
    source = tmp_path / "source.pdf"
    watermarked = tmp_path / "watermarked.pdf"
    numbered = tmp_path / "numbered.pdf"
    _make_pdf(source, pages=2)

    pdf_tools.watermark_text(source, watermarked, "ทดสอบ WATERMARK", opacity=0.2, rotation=30)
    pdf_tools.add_page_numbers(watermarked, numbered, format_text="หน้า {page} / {total}")

    assert watermarked.stat().st_size > 0
    reader = PdfReader(str(numbered))
    assert len(reader.pages) == 2
    assert numbered.stat().st_size > source.stat().st_size


def test_stamp_pdf(tmp_path: Path):
    source = tmp_path / "source.pdf"
    stamp = tmp_path / "stamp.pdf"
    output = tmp_path / "stamped.pdf"
    _make_pdf(source, pages=2)
    _make_pdf(stamp, text="STAMP", pages=1, size=(200, 80))

    pdf_tools.stamp_pdf(source, stamp, output, position="bottom-right", scale=0.25)

    assert len(PdfReader(str(output)).pages) == 2
    assert output.stat().st_size > 0


def test_page_range_validator_rejects_option_injection():
    with pytest.raises(ValueError, match="page range"):
        pdf_tools._validated_page_range("--help")
    with pytest.raises(ValueError, match="page range"):
        pdf_tools._validated_page_range("1-z;touch")


def test_language_validator_rejects_command_metacharacters():
    with pytest.raises(ValueError, match="languages"):
        pdf_tools._validated_languages("eng;touch")
    with pytest.raises(ValueError, match="languages"):
        pdf_tools._validated_languages("eng\n--side-effect")


def test_run_rejects_untrusted_executable():
    with pytest.raises(ValueError, match="untrusted PDF command"):
        pdf_tools._run(["sh", "-c", "true"])


def test_thai_overlay_font_preserves_latin_letters_digits_and_punctuation(tmp_path: Path):
    if not any(Path(path).is_file() for path in (
        "/usr/share/fonts/truetype/noto/NotoSansThai-Regular.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansThai-Regular.ttf",
    )):
        pytest.skip("Noto Sans Thai is installed in the pinned API image")
    source = tmp_path / "source.pdf"
    _make_pdf(source, pages=2)
    watermark = tmp_path / "watermark.pdf"
    pdf_tools.watermark_text(source, watermark, "ตรวจแล้ว RCAT 2026", rotation=0)
    numbered = tmp_path / "numbered.pdf"
    pdf_tools.add_page_numbers(source, numbered, format_text="หน้า {page} / {total}")
    for idx, page in enumerate(PdfReader(watermark).pages, 1):
        text = page.extract_text()
        assert f"base-{idx}" in text
        assert "ตรวจแล้ว RCAT 2026" in text
    for idx, page in enumerate(PdfReader(numbered).pages, 1):
        text = page.extract_text()
        assert f"base-{idx}" in text
        assert f"หน้า {idx} / 2" in text


@pytest.mark.skipif(shutil.which("pdftotext") is None, reason="Poppler is installed in the API image")
def test_page_numbers_stay_at_visible_bottom_on_rotated_pages(tmp_path: Path):
    raw = tmp_path / "raw.pdf"
    source = tmp_path / "rotated.pdf"
    result = tmp_path / "numbered.pdf"
    fixture = canvas.Canvas(str(raw), pagesize=(595, 842))
    for index in range(4):
        fixture.drawString(72, 760, f"fixture-{index + 1}")
        fixture.linkURL("https://example.invalid/", (72, 745, 180, 770), relative=0)
        fixture.showPage()
    fixture.save()
    writer = PdfWriter(clone_from=raw)
    rotations = [0, 90, 180, 270]
    for page, rotation in zip(writer.pages, rotations, strict=True):
        if rotation:
            page.rotate(rotation)
    writer.write(source)
    original = source.read_bytes()

    pdf_tools.add_page_numbers(source, result, format_text="PAGE {page} OF {total}")

    assert source.read_bytes() == original
    before, after = PdfReader(source), PdfReader(result)
    assert [page.rotation for page in after.pages] == rotations
    for old, new in zip(before.pages, after.pages, strict=True):
        assert old.mediabox == new.mediabox
        assert old.cropbox == new.cropbox
        assert old["/Annots"][0].get_object()["/Rect"] == new["/Annots"][0].get_object()["/Rect"]
    layout = subprocess.check_output(["pdftotext", "-bbox", str(result), "-"], text=True)
    pages = ET.fromstring(layout).findall(".//{*}page")
    assert len(pages) == 4
    for page, rotation in zip(pages, rotations, strict=True):
        # Poppler reports raw page dimensions but displayed word coordinates.
        height = float(page.attrib["width" if rotation in (90, 270) else "height"])
        number = next(word for word in page.findall(".//{*}word") if word.text == "PAGE")
        assert height - 40 < float(number.attrib["yMin"]) < height
        assert float(number.attrib["xMax"]) - float(number.attrib["xMin"]) > (
            float(number.attrib["yMax"]) - float(number.attrib["yMin"])
        )
