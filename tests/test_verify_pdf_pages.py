"""The sample scanner must fail structural mismatches and total mismatches."""

import asyncio
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from tests.test_pdf_structure import _object_offset_pdf

_SPEC = importlib.util.spec_from_file_location(
    "verify_pdf_pages", Path(__file__).parents[1] / "scripts/verify_pdf_pages.py"
)
assert _SPEC is not None and _SPEC.loader is not None
scanner = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(scanner)


@pytest.mark.parametrize(
    ("field", "value"), [("root_count", 3), ("duplicate_page_references", 1), ("product_pages", 1)]
)
def test_scan_structure_mismatch_is_a_failure(field, value):
    result = {"root_count": 2, "native_pages": 2, "product_pages": 2, "duplicate_page_references": 0}
    assert scanner._structure_errors(result) == []
    result[field] = value
    assert scanner._structure_errors(result)


def test_expected_total_mismatch_fails_without_claiming_official_provenance(tmp_path, monkeypatch):
    class Completed:
        stdout = json.dumps({"status": "PASS", "product_pages": 2})
        stderr = ""
        returncode = 0

    monkeypatch.setattr(scanner.subprocess, "run", lambda *a, **kw: Completed())
    output = tmp_path / "scan.json"
    monkeypatch.setattr(
        sys,
        "argv",
        ["verify", "--pdf", str(tmp_path / "sample.pdf"), "--output", str(output), "--expected-total-pages", "1151"],
    )
    assert scanner.main() == 1
    result = json.loads(output.read_text())
    assert result["sample_status"] == "FAIL"
    assert result["official_total_pages"] == "UNKNOWN"
    assert result["official_data_validation"] == "UNKNOWN"


def test_actual_duplicate_page_sample_cannot_report_pass(tmp_path):
    # Keep the independent native reader path real, including page enumeration.
    from pypdf import PdfWriter
    from pypdf.generic import ArrayObject, DictionaryObject

    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.add_blank_page(width=100, height=100)
    pages = writer._root_object["/Pages"]
    assert isinstance(pages, DictionaryObject)
    kids = pages["/Kids"]
    assert isinstance(kids, ArrayObject)
    kids[1] = kids[0]
    path = tmp_path / "duplicate.pdf"
    with path.open("wb") as file:
        writer.write(file)
    result = asyncio.run(scanner.scan(path))
    assert result["duplicate_page_references"] == 1
    assert result["status"] == "FAIL"
    assert "Duplicate page object reference" in " ".join(result["errors"])


@pytest.mark.parametrize("referenced", [False, True])
def test_scan_rejects_object_number_tail_offsets(tmp_path, referenced):
    path = tmp_path / "object-offset.pdf"
    path.write_bytes(_object_offset_pdf(referenced=referenced))
    result = asyncio.run(scanner.scan(path))
    assert result["status"] == "FAIL"
    assert "Object xref offset is not at a token boundary" in " ".join(result["errors"])
    assert any("direct-object xref offsets" in scope for scope in result["integrity_scope"])


def test_scan_accepts_normal_object_offsets_with_explicit_scope(tmp_path):
    path = tmp_path / "valid-offset.pdf"
    path.write_bytes(_object_offset_pdf(corrupt=False))
    result = asyncio.run(scanner.scan(path))
    assert result["status"] == "PASS"
    assert result["direct_object_offsets_checked"] == 7
    assert len(result["integrity_scope"]) == 3
