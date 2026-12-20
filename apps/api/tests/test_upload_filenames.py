"""Regression: Thai filenames retain their actual suffix through API upload."""
from io import BytesIO
from pathlib import Path
from urllib.parse import unquote
import hashlib

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from app import security, storage
from app.config import get_settings
from app.main import app
from app.routers import files


@pytest.fixture
def upload_client(tmp_path, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "storage_backend", "local")
    monkeypatch.setattr(settings, "rcat_institutional_only", False)
    # Keep the real HTTP route, authentication, validation, and storage. The
    # external antivirus service is the only upload dependency stubbed here.
    scans = []
    def scan(path):
        scans.append(path.read_bytes())
        return "clean"
    monkeypatch.setattr(files, "scan_file", scan)
    client = TestClient(app)
    client.headers.update({"X-API-Key": security.settings.admin_api_key})
    return client, tmp_path, scans


def pdf_bytes():
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    data = BytesIO()
    writer.write(data)
    return data.getvalue()


@pytest.mark.parametrize("name,display", [
    ("รายงาน.pdf", "รายงาน.pdf"),
    ("แบบทดสอบภาษาไทย.PDF", "แบบทดสอบภาษาไทย.PDF"),
    ("rcat_รายงาน.pdf", "rcat_รายงาน.pdf"),
    ("../รายงาน.pdf", "รายงาน.pdf"),
    (r"C:\fakepath\รายงาน.pdf", "รายงาน.pdf"),
    ("report final.pdf", "report_final.pdf"),
])
def test_upload_and_download_keep_safe_filename(upload_client, name, display):
    client, data_dir, scans = upload_client
    content = pdf_bytes()
    response = client.post("/api/v1/files", files={"file": (name, content, "application/pdf")})
    assert response.status_code == 200, response.text
    record = response.json()
    assert record["original_name"] == display
    assert record["content_type"] == "application/pdf"
    assert record["sha256"] == hashlib.sha256(content).hexdigest()
    assert scans == [content]
    stored = list((data_dir / "originals").iterdir())
    assert len(stored) == 1 and stored[0].is_file()
    assert stored[0].read_bytes() == content
    assert stored[0].name.endswith(display)
    download = client.get(f"/api/v1/files/{record['id']}/download")
    assert download.status_code == 200
    assert download.content == content
    assert display in unquote(download.headers["content-disposition"])


def test_long_thai_name_keeps_suffix_and_fits_storage_component(upload_client):
    client, data_dir, _ = upload_client
    content = pdf_bytes()
    response = client.post("/api/v1/files", files={"file": ("ก" * 200 + ".pdf", content, "application/pdf")})
    assert response.status_code == 200, response.text
    display = response.json()["original_name"]
    assert display.startswith("ก") and display.endswith(".pdf")
    assert len(display.encode("utf-8")) <= 180
    stored = next((data_dir / "originals").iterdir())
    assert len(stored.name.encode("utf-8")) <= 255
    assert stored.read_bytes() == content


@pytest.mark.parametrize("name,valid_bytes", [
    ("รายงาน.pdf", False),
    ("รายงาน.pdf.exe", True),
    ("รายงาน.pdf\u200b", True),
    ("รายงาน", True),
])
def test_thai_filename_does_not_bypass_type_or_signature_validation(upload_client, name, valid_bytes):
    client, data_dir, scans = upload_client
    content = pdf_bytes() if valid_bytes else b"not a PDF"
    response = client.post("/api/v1/files", files={"file": (name, content, "application/pdf")})
    assert response.status_code == 415, response.text
    assert scans == [content]
    assert not list((data_dir / "originals").iterdir())
    assert not [p for p in (data_dir / "temporary").iterdir() if p.is_file()]


def test_safe_filename_drops_controls_and_preserves_ascii_extension():
    name = storage.safe_filename("รายงาน\u202e\r\n.pdf")
    assert name == "รายงาน.pdf"
    assert Path(name).suffix == ".pdf"
