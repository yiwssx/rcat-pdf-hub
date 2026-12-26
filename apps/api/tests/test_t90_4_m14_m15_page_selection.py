"""M14/M15: real page content/order, strict bad-page refusal and owner gates."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from fastapi import HTTPException
from pydantic import ValidationError
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject, DictionaryObject, NameObject, NumberObject, TextStringObject,
)
import pytest
from reportlab.pdfgen.canvas import Canvas

from app.config import get_settings
from app.queue import queue_class_for_operation
from app.routers import manage_page_tools
from app.services.pdf_page_selection import select_pdf_pages
from app.worker_tasks import _output_spec_for_job


def _pdf(path: Path, count=4):
    canvas = Canvas(str(path), pagesize=(250, 160))
    for number in range(1, count+1):
        canvas.drawString(28, 90, f"Unique source page {number}")
        canvas.showPage()
    canvas.save()


@pytest.mark.parametrize("operation,pages,expected", [
    ("delete", [2, 4], [1, 3]),
    ("delete", [1, 2, 3], [4]),
    ("reorder", [4, 2, 1, 3], [4, 2, 1, 3]),
    ("reorder", [1, 2, 3, 4], [1, 2, 3, 4]),
])
def test_real_pdf_selection_preserves_correct_page_contents(
    tmp_path, operation, pages, expected,
):
    source = tmp_path / "source.pdf"
    output = tmp_path / "selected.pdf"
    _pdf(source)
    before = source.read_bytes()
    select_pdf_pages(source, output, operation=operation, pages=pages)
    assert source.read_bytes() == before
    result = PdfReader(str(output), strict=True)
    assert len(result.pages) == len(expected)
    for n, page in zip(expected, result.pages):
        assert f"Unique source page {n}" in (page.extract_text() or "")


def test_real_page_selection_removes_links_to_deleted_pages(tmp_path):
    source = tmp_path / "linked.pdf"
    canvas = Canvas(str(source), pagesize=(250, 160))
    canvas.bookmarkPage("first")
    canvas.drawString(28, 90, "Unique source page 1")
    canvas.linkRect("keep", "second", (10, 10, 40, 30))
    canvas.linkRect("remove", "third", (50, 10, 80, 30))
    canvas.linkURL("https://example.org", (90, 10, 120, 30))
    canvas.showPage()
    for number, name in ((2, "second"), (3, "third")):
        canvas.bookmarkPage(name)
        canvas.drawString(28, 90, f"Unique source page {number}")
        canvas.showPage()
    canvas.save()
    before = source.read_bytes()

    # The same source has direct destinations and an internal GoTo action.
    writer = PdfWriter(clone_from=str(source))
    removed = writer.pages[0]["/Annots"][1].get_object()
    removed[NameObject("/A")] = DictionaryObject({
        NameObject("/S"): NameObject("/GoTo"),
        NameObject("/D"): removed.pop("/Dest"),
    })
    action_source = tmp_path / "action.pdf"
    writer.write(str(action_source))
    action_before = action_source.read_bytes()

    for index, item in enumerate((source, action_source)):
        output = tmp_path / f"selected-{index}.pdf"
        select_pdf_pages(item, output, operation="delete", pages=[3])
        result = PdfReader(str(output), strict=True)
        assert len(result.pages) == 2
        annotations = [ref.get_object() for ref in result.pages[0]["/Annots"]]
        assert len(annotations) == 2
        direct, external = annotations
        assert direct["/Dest"][0] == result.pages[1].indirect_reference
        assert external["/A"]["/URI"] == "https://example.org"
        assert "Unique source page 2" in result.pages[1].extract_text()

        reordered = tmp_path / f"reordered-{index}.pdf"
        select_pdf_pages(item, reordered, operation="reorder", pages=[3, 1, 2])
        result = PdfReader(str(reordered), strict=True)
        annotations = [ref.get_object() for ref in result.pages[1]["/Annots"]]
        assert len(annotations) == 3
        assert annotations[0]["/Dest"][0] == result.pages[2].indirect_reference
        target = annotations[1]["/Dest"] if index == 0 else annotations[1]["/A"]["/D"]
        assert target[0] == result.pages[0].indirect_reference
        assert annotations[2]["/A"]["/URI"] == "https://example.org"

    assert source.read_bytes() == before
    assert action_source.read_bytes() == action_before


@pytest.mark.parametrize("legacy_names", [False, True])
def test_named_links_to_deleted_pages_are_removed(tmp_path, legacy_names):
    source = tmp_path / "base.pdf"
    _pdf(source, count=3)
    writer = PdfWriter(clone_from=str(source))
    named = NameObject if legacy_names else TextStringObject
    keep_name = "/keep" if legacy_names else "keep"
    remove_name = "/remove" if legacy_names else "remove"
    if legacy_names:
        writer.root_object[NameObject("/Dests")] = DictionaryObject({
            NameObject(name): ArrayObject([
                writer.pages[index].indirect_reference, NameObject("/Fit"),
            ])
            for name, index in ((keep_name, 1), (remove_name, 2))
        })
    else:
        writer.add_named_destination(keep_name, 1)
        writer.add_named_destination(remove_name, 2)

    for name in (keep_name, remove_name):
        for action in (False, True):
            annotation = DictionaryObject({
                NameObject("/Type"): NameObject("/Annot"),
                NameObject("/Subtype"): NameObject("/Link"),
                NameObject("/Rect"): ArrayObject([NumberObject(n) for n in (10, 10, 40, 30)]),
            })
            if action:
                annotation[NameObject("/A")] = DictionaryObject({
                    NameObject("/S"): NameObject("/GoTo"),
                    NameObject("/D"): named(name),
                })
            else:
                annotation[NameObject("/Dest")] = named(name)
            writer.add_annotation(0, annotation)

    # A remote GoTo with the same name targets another document, not the removed page.
    writer.add_annotation(0, DictionaryObject({
        NameObject("/Type"): NameObject("/Annot"),
        NameObject("/Subtype"): NameObject("/Link"),
        NameObject("/Rect"): ArrayObject([NumberObject(n) for n in (50, 10, 90, 30)]),
        NameObject("/A"): DictionaryObject({
            NameObject("/S"): NameObject("/GoToR"),
            NameObject("/F"): TextStringObject("other.pdf"),
            NameObject("/D"): named(remove_name),
        }),
    }))
    linked = tmp_path / "named.pdf"
    writer.write(str(linked))
    before = linked.read_bytes()
    original = PdfReader(str(linked), strict=True)
    assert original.named_destinations[keep_name].page == original.pages[1].indirect_reference
    assert original.named_destinations[remove_name].page == original.pages[2].indirect_reference

    output = tmp_path / "deleted.pdf"
    select_pdf_pages(linked, output, operation="delete", pages=[3])
    result = PdfReader(str(output), strict=True)
    annotations = [ref.get_object() for ref in result.pages[0]["/Annots"]]
    assert len(result.pages) == 2
    assert len(annotations) == 3
    assert remove_name not in result.named_destinations
    if legacy_names:
        assert annotations[0]["/Dest"][0] == result.pages[1].indirect_reference
        assert annotations[1]["/A"]["/D"][0] == result.pages[1].indirect_reference
    else:
        assert result.named_destinations[keep_name].page == result.pages[1].indirect_reference
        assert annotations[0]["/Dest"] == keep_name
        assert annotations[1]["/A"]["/D"] == keep_name
    assert annotations[2]["/A"]["/S"] == "/GoToR"
    assert annotations[2]["/A"]["/D"] == remove_name

    output = tmp_path / "reordered.pdf"
    select_pdf_pages(linked, output, operation="reorder", pages=[3, 1, 2])
    result = PdfReader(str(output), strict=True)
    annotations = [ref.get_object() for ref in result.pages[1]["/Annots"]]
    assert len(annotations) == 5
    if legacy_names:
        assert annotations[0]["/Dest"][0] == result.pages[2].indirect_reference
        assert annotations[1]["/A"]["/D"][0] == result.pages[2].indirect_reference
        assert annotations[2]["/Dest"][0] == result.pages[0].indirect_reference
        assert annotations[3]["/A"]["/D"][0] == result.pages[0].indirect_reference
    else:
        assert result.named_destinations[keep_name].page == result.pages[2].indirect_reference
        assert result.named_destinations[remove_name].page == result.pages[0].indirect_reference
        assert annotations[2]["/Dest"] == remove_name
        assert annotations[3]["/A"]["/D"] == remove_name
    assert linked.read_bytes() == before


@pytest.mark.parametrize("operation,pages", [
    ("delete", [1, 1]), ("delete", [0]), ("delete", [5]),
    ("delete", [1, 2, 3, 4]), ("delete", [True]),
    ("reorder", [4, 3, 2]), ("reorder", [4, 3, 2, 2]),
    ("reorder", [0, 1, 2, 3]), ("reorder", [1, 2, 3, 5]),
    ("reorder", [1, 2, 3, "4"]),
])
def test_invalid_pages_fail_without_output(tmp_path, operation, pages):
    source = tmp_path / "source.pdf"
    _pdf(source)
    output = tmp_path / "unsafe.pdf"
    with pytest.raises(ValueError):
        select_pdf_pages(source, output, operation=operation, pages=pages)
    assert not output.exists()


def test_encrypted_symlink_and_existing_output_refused(tmp_path):
    source = tmp_path / "source.pdf"
    _pdf(source)
    link = tmp_path / "link.pdf"
    link.symlink_to(source)
    with pytest.raises(ValueError):
        select_pdf_pages(link, tmp_path / "link-output.pdf",
                         operation="delete", pages=[1])
    prior = tmp_path / "prior.pdf"
    prior.write_bytes(b"do-not-overwrite")
    with pytest.raises(ValueError):
        select_pdf_pages(source, prior, operation="delete", pages=[1])
    assert prior.read_bytes() == b"do-not-overwrite"
    writer = PdfWriter()
    writer.append(PdfReader(str(source)))
    writer.encrypt("secret")
    locked = tmp_path / "locked.pdf"
    with locked.open("wb") as stream:
        writer.write(stream)
    with pytest.raises(ValueError, match="Encrypted"):
        select_pdf_pages(locked, tmp_path / "decrypted.pdf",
                         operation="reorder", pages=[1, 2, 3, 4])


def _record(*, owner="member-a", mime="application/pdf", name="source.pdf",
            size=1234, expired=False):
    return SimpleNamespace(
        source_system=owner, content_type=mime, original_name=name, size=size,
        expires_at=(datetime.now(timezone.utc)-timedelta(days=1)) if expired else None,
    )


def _post(monkeypatch, rec, op):
    monkeypatch.setattr(
        manage_page_tools, "_create_job",
        lambda db, principal, operation, ids, params:
            {"operation": operation, "ids": ids, "params": params,
             "owner": principal.name},
    )
    principal = SimpleNamespace(name="member-a")
    db = SimpleNamespace(get=lambda model, fid: rec)
    if op == "delete-pdf-pages":
        return manage_page_tools.delete_pages(
            manage_page_tools.DeletePagesRequest(file_id="file-id", pages=[2]),
            principal=principal, db=db,
        )
    return manage_page_tools.reorder_pages(
        manage_page_tools.ReorderPagesRequest(file_id="file-id",
                                              order=[2, 1]),
        principal=principal, db=db,
    )


@pytest.mark.parametrize("op", ["delete-pdf-pages", "reorder-pdf-pages"])
def test_default_off_and_authorized_queue_workflow(monkeypatch, op):
    monkeypatch.setattr(get_settings(), "manage_page_tools_enabled", False)
    assert _output_spec_for_job(op) == (".pdf", "application/pdf")
    with pytest.raises(ValueError):
        queue_class_for_operation(op)
    with pytest.raises(HTTPException) as error:
        _post(monkeypatch, _record(), op)
    assert error.value.status_code == 404
    monkeypatch.setattr(get_settings(), "manage_page_tools_enabled", True)
    assert queue_class_for_operation(op) == "pdf"
    result = _post(monkeypatch, _record(), op)
    assert result["operation"] == op and result["owner"] == "member-a"
    assert result["params"]["pages"] == (
        [2] if op == "delete-pdf-pages" else [2, 1]
    )


@pytest.mark.parametrize("record,status", [
    (_record(owner="member-b"), 403),
    (_record(mime="image/png"), 415),
    (_record(name="wrong.bin"), 415),
    (_record(expired=True), 410),
    (_record(size=25 * 1024 * 1024), 413),
])
def test_user_ownership_expiry_mime_budget(monkeypatch, record, status):
    monkeypatch.setattr(get_settings(), "manage_page_tools_enabled", True)
    for op in ("delete-pdf-pages", "reorder-pdf-pages"):
        with pytest.raises(HTTPException) as error:
            _post(monkeypatch, record, op)
        assert error.value.status_code == status


def test_page_request_schema_is_strict():
    with pytest.raises(ValidationError):
        manage_page_tools.DeletePagesRequest(file_id="a", pages=[True])
    with pytest.raises(ValidationError):
        manage_page_tools.ReorderPagesRequest(file_id="a", order=["1", 2])
    with pytest.raises(ValidationError):
        manage_page_tools.DeletePagesRequest(
            file_id="a", pages=[1], url="http://127.0.0.1",
        )
