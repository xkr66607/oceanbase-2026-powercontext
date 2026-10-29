"""Byte-level xref and object-stream corruption regressions."""

import re

import pytest

from powercontext.sources.pdf_pages import PDFDocumentInput, parse_pdf_document


def _stream(data, attributes=b""):
    return b"<< /Length " + str(len(data)).encode() + b" " + attributes + b" >>\nstream\n" + data + b"\nendstream"


def _objects():
    return {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 5 0 R /Resources << /Font << /F1 6 0 R >> >> >>",
        4: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 7 0 R /Resources << /Font << /F1 6 0 R >> >> >>",
        5: _stream(b"BT /F1 12 Tf 50 700 Td (First page) Tj ET"),
        6: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        7: _stream(b"BT /F1 12 Tf 50 700 Td (Second page) Tj ET"),
    }


def _pdf(objects=None, entries=None):
    objects = _objects() if objects is None else objects
    data = bytearray(b"%PDF-1.7\n")
    offsets = {}
    for n, value in objects.items():
        offsets[n] = len(data)
        data += f"{n} 0 obj\n".encode() + value + b"\nendobj\n"
    xref_offset = len(data)
    records = {n: (1, offset, 0) for n, offset in offsets.items()}
    records[0] = (0, 0, 65535)
    records[9] = (1, xref_offset, 0)
    records.update(entries or {})
    payload = b"".join(
        bytes([kind]) + a.to_bytes(4, "big") + b.to_bytes(2, "big")
        for kind, a, b in (records.get(n, (0, 0, 0)) for n in range(10))
    )
    data += b"9 0 obj\n" + _stream(payload, b"/Type /XRef /Size 10 /W [1 4 2] /Root 1 0 R") + b"\nendobj\n"
    data += f"startxref\n{xref_offset}\n%%EOF\n".encode()
    return bytes(data)


def _parse(raw):
    return parse_pdf_document(PDFDocumentInput(document_id="structure", content=raw))


def test_valid_xref_stream_and_text_are_readable():
    pages = _parse(_pdf())
    assert len(pages) == 2
    assert "First page" in pages[0].text and "Second page" in pages[1].text


@pytest.mark.parametrize("array", [False, True])
def test_xref_stream_free_contents_rejects_whole_document(array):
    objects = _objects()
    if array:
        objects[4] = objects[4].replace(b"/Contents 7 0 R", b"/Contents [7 0 R]")
    with pytest.raises(ValueError):
        _parse(_pdf(objects, {7: (0, 0, 1)}))


def test_missing_object_in_declared_object_stream_is_rejected():
    objects = _objects()
    del objects[7]
    objects[8] = _stream(b"8 0 null", b"/Type /ObjStm /N 1 /First 4")
    with pytest.raises(ValueError):
        _parse(_pdf(objects, {7: (2, 8, 0)}))


def test_live_null_in_object_stream_is_a_valid_blank_page():
    objects = _objects()
    del objects[7]
    objects[8] = _stream(b"7 0 null", b"/Type /ObjStm /N 1 /First 4")
    pages = _parse(_pdf(objects, {7: (2, 8, 0)}))
    assert len(pages) == 2 and pages[1].text == ""


@pytest.mark.parametrize("free", [False, True])
def test_latest_incremental_xref_state_is_authoritative(free):
    raw = _pdf()
    match = re.search(rb"startxref\n(\d+)", raw)
    assert match is not None
    previous = int(match[1])
    offset = len(raw)
    if free:
        update = b"xref\n7 1\n0000000000 00001 f \n"
    else:
        update = b"7 0 obj\nnull\nendobj\n"
        update += f"xref\n7 1\n{offset:010d} 00000 n \n".encode()
        offset += len(b"7 0 obj\nnull\nendobj\n")
    raw += update + f"trailer\n<< /Size 10 /Root 1 0 R /Prev {previous} >>\nstartxref\n{offset}\n%%EOF\n".encode()
    if free:
        with pytest.raises(ValueError):
            _parse(raw)
    else:
        assert _parse(raw)[1].text == ""


def test_broken_startxref_is_not_silently_repaired():
    raw = re.sub(rb"startxref\n\d+", b"startxref\n1", _pdf())
    with pytest.raises(ValueError):
        _parse(raw)


def test_inconsistent_page_tree_count_is_rejected():
    objects = _objects()
    objects[2] = objects[2].replace(b"/Count 2", b"/Count 3")
    with pytest.raises(ValueError):
        _parse(_pdf(objects))


def test_xref_object_offset_must_not_be_repaired_by_scanning_old_bytes():
    with pytest.raises(ValueError):
        _parse(_pdf(entries={7: (1, 1, 0)}))


def test_circular_xref_stream_prev_is_rejected():
    raw = _pdf()
    match = re.search(rb"startxref\n(\d+)", raw)
    assert match is not None
    raw = raw.replace(b"/Type /XRef /Size 10", b"/Type /XRef /Prev " + match[1] + b" /Size 10")
    with pytest.raises(ValueError):
        _parse(raw)


def test_incremental_xref_stream_free_overrides_old_live_stream():
    raw = _pdf()
    match = re.search(rb"startxref\n(\d+)", raw)
    assert match is not None
    offset = len(raw)
    payload = bytes([0]) + bytes(4) + (1).to_bytes(2, "big") + bytes([1]) + offset.to_bytes(4, "big") + bytes(2)
    attributes = b"/Type /XRef /Size 11 /Index [7 1 10 1] /W [1 4 2] /Root 1 0 R /Prev " + match[1]
    raw += b"10 0 obj\n" + _stream(payload, attributes) + b"\nendobj\n" + f"startxref\n{offset}\n%%EOF\n".encode()
    with pytest.raises(ValueError):
        _parse(raw)


def test_malformed_incremental_xref_entry_is_not_recovered_from_old_object():
    raw = _pdf()
    match = re.search(rb"startxref\n(\d+)", raw)
    assert match is not None
    offset = len(raw)
    raw += (
        b"xref\n7 1\nxxxxxxxxxx 00000 n \n"
        + f"trailer\n<< /Size 10 /Root 1 0 R /Prev {int(match[1])} >>\nstartxref\n{offset}\n%%EOF\n".encode()
    )
    with pytest.raises(ValueError):
        _parse(raw)
