"""Object identity is numeric; PDF whitespace and leading zeros remain legal."""

import io

import pytest
from pypdf import PdfReader

from powercontext.sources.pdf_pages import PDFDocumentInput, parse_pdf_document
from tests.test_pdf_structure import _objects


@pytest.mark.parametrize("header", [b"007 0 obj", b"7 000 obj", b"7\x000\x00obj"])
def test_numeric_object_headers_preserve_exact_identity(header):
    data = bytearray(b"%PDF-1.7\n")
    offsets = {}
    for number, value in _objects().items():
        offsets[number] = len(data)
        data += (header if number == 7 else f"{number} 0 obj".encode()) + b"\n" + value + b"\nendobj\n"
    xref = len(data)
    data += b"xref\n0 8\n0000000000 65535 f \n"
    for number in range(1, 8):
        data += f"{offsets[number]:010d} 00000 n \n".encode()
    data += f"trailer\n<< /Size 8 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    native = PdfReader(io.BytesIO(data), strict=True)
    expected = [page.extract_text() for page in native.pages]
    pages = parse_pdf_document(PDFDocumentInput(document_id="header", content=bytes(data)))
    assert [page.text for page in pages] == expected == ["First page", "Second page"]
