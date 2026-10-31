"""Legal PDF object indirection must survive independent page-tree validation."""

import hashlib
import io

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject, NameObject, NullObject, NumberObject

from powercontext.sources.pdf_pages import PDFDocumentInput, parse_pdf_document
from tests.test_pdf_pages import _pdf_with_text
from tests.test_pdf_structure import _assert_reason


def _document(fields, encrypted=False, corruption=None):
    writer = PdfWriter(clone_from=io.BytesIO(_pdf_with_text(["First page", "Second page", ""])))
    root = writer.root_object["/Pages"]
    assert isinstance(root, DictionaryObject)
    kids = root["/Kids"]
    assert isinstance(kids, ArrayObject)
    if corruption == "duplicate":
        root[NameObject("/Kids")] = ArrayObject([kids[0], kids[0], kids[2]])
    elif corruption == "contents":
        writer.pages[1][NameObject("/Contents")] = NumberObject(42)
    for field in fields:
        root[NameObject(field)] = writer._add_object(root[field])
    if "/Type" in fields:
        writer.pages[0][NameObject("/Type")] = writer._add_object(NameObject("/Page"))
    if corruption in {"count-null", "count-wrong", "kids-null", "kids-number", "type"}:
        field, value = {
            "count-null": ("/Count", NullObject()),
            "count-wrong": ("/Count", NumberObject(2)),
            "kids-null": ("/Kids", NullObject()),
            "kids-number": ("/Kids", NumberObject(3)),
            "type": ("/Type", NameObject("/Bogus")),
        }[corruption]
        root[NameObject(field)] = writer._add_object(value)
    elif corruption in {"count-absent", "kids-absent"}:
        field = "/Count" if corruption == "count-absent" else "/Kids"
        root[NameObject(field)] = IndirectObject(999, 0, writer)
    if encrypted:
        writer.encrypt("")
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


@pytest.mark.parametrize("encrypted", [False, True])
@pytest.mark.parametrize("fields", [(), ("/Count",), ("/Kids",), ("/Type",), ("/Count", "/Kids", "/Type")])
def test_direct_and_indirect_page_tree_values_keep_all_text_and_blank_pages(fields, encrypted):
    raw = _document(fields, encrypted)
    native = PdfReader(io.BytesIO(raw), strict=True)
    if encrypted:
        assert native.decrypt("")
    expected = [page.extract_text() or "" for page in native.pages]
    assert len(expected) == 3
    assert "First page" in expected[0] and "Second page" in expected[1] and not expected[2].strip()
    pages = parse_pdf_document(PDFDocumentInput(document_id="indirect-tree", content=raw))
    assert [p.page_number for p in pages] == [1, 2, 3]
    assert [p.text for p in pages] == expected
    assert all(p.document_id == "indirect-tree" and p.document_sha256 == hashlib.sha256(raw).hexdigest() for p in pages)


@pytest.mark.parametrize("encrypted", [False, True])
@pytest.mark.parametrize(
    ("corruption", "reason"),
    [
        ("count-null", "Page tree count must be a nonnegative integer"),
        ("count-wrong", "Page tree count does not match physical pages"),
        ("kids-null", "Invalid page tree"),
        ("kids-number", "Invalid page tree"),
        ("count-absent", "Reference targets an absent object"),
        ("kids-absent", "Reference targets an absent object"),
        ("duplicate", "Duplicate page object reference"),
        ("contents", "PDF page 2 could not be parsed"),
        ("type", "Invalid page tree"),
    ],
)
def test_resolving_legal_indirection_does_not_relax_atomic_failure(corruption, reason, encrypted):
    raw = _document(("/Count", "/Kids", "/Type"), encrypted, corruption)
    _assert_reason(raw, reason)
