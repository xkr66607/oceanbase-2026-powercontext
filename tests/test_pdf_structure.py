"""Byte-level xref and object-stream corruption regressions."""

import io
import re

import pytest
from pypdf.errors import PdfReadError
from pypdf.generic import IndirectObject

from powercontext.sources.pdf_pages import PDFDocumentInput, _PDFReader, parse_pdf_document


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


def _pdf(objects=None, entries=None, prefix=b"", cycle=False):
    objects = _objects() if objects is None else objects
    data = bytearray(b"%PDF-1.7\n")
    offsets = {}
    for n, value in objects.items():
        offsets[n] = len(data)
        data += f"{n} 0 obj\n".encode() + value + b"\nendobj\n"
    pointer = len(data)
    data += prefix
    xref_offset = len(data)
    records = {n: (1, offset, 0) for n, offset in offsets.items()}
    records[0] = (0, 0, 65535)
    records[9] = (1, xref_offset, 0)
    records.update(entries or {})
    payload = b"".join(
        bytes([kind]) + a.to_bytes(4, "big") + b.to_bytes(2, "big")
        for kind, a, b in (records.get(n, (0, 0, 0)) for n in range(10))
    )
    attributes = b"/Type /XRef /Size 10 /W [1 4 2] /Root 1 0 R"
    if cycle:
        attributes += f" /Prev {pointer}".encode()
    data += b"9 0 obj\n" + _stream(payload, attributes) + b"\nendobj\n"
    data += f"startxref\n{pointer}\n%%EOF\n".encode()
    return bytes(data)


def _assert_reason(raw, reason):
    with pytest.raises(ValueError) as caught:
        _parse(raw)
    error = caught.value
    messages = []
    while error is not None:
        messages.append(str(error))
        error = error.__cause__
    assert re.search(reason, " | ".join(messages)), messages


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
    _assert_reason(_pdf(objects, {7: (0, 0, 1)}), "freed object")


def test_missing_object_in_declared_object_stream_is_rejected():
    objects = _objects()
    del objects[7]
    objects[8] = _stream(b"8 0 null", b"/Type /ObjStm /N 1 /First 4")
    _assert_reason(_pdf(objects, {7: (2, 8, 0)}), "fatal error in strict mode")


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
        _assert_reason(raw, "freed object")
    else:
        assert _parse(raw)[1].text == ""


def test_broken_startxref_is_not_silently_repaired():
    raw = re.sub(rb"startxref\n\d+", b"startxref\n1", _pdf())
    _assert_reason(raw, "Invalid cross-reference target")


def test_inconsistent_page_tree_count_is_rejected():
    objects = _objects()
    objects[2] = objects[2].replace(b"/Count 2", b"/Count 3")
    _assert_reason(_pdf(objects), "Page tree count")


def test_xref_object_offset_must_not_be_repaired_by_scanning_old_bytes():
    _assert_reason(_pdf(entries={7: (1, 1, 0)}), "offset does not identify")


def test_circular_xref_stream_prev_is_rejected():
    raw = _pdf()
    match = re.search(rb"startxref\n(\d+)", raw)
    assert match is not None
    raw = raw.replace(b"/Type /XRef /Size 10", b"/Type /XRef /Prev " + match[1] + b" /Size 10")
    _assert_reason(raw, "Circular cross-reference chain")


def test_incremental_xref_stream_free_overrides_old_live_stream():
    raw = _pdf()
    match = re.search(rb"startxref\n(\d+)", raw)
    assert match is not None
    offset = len(raw)
    payload = bytes([0]) + bytes(4) + (1).to_bytes(2, "big") + bytes([1]) + offset.to_bytes(4, "big") + bytes(2)
    attributes = b"/Type /XRef /Size 11 /Index [7 1 10 1] /W [1 4 2] /Root 1 0 R /Prev " + match[1]
    raw += b"10 0 obj\n" + _stream(payload, attributes) + b"\nendobj\n" + f"startxref\n{offset}\n%%EOF\n".encode()
    _assert_reason(raw, "freed object")


def test_malformed_incremental_xref_entry_is_not_recovered_from_old_object():
    raw = _pdf()
    match = re.search(rb"startxref\n(\d+)", raw)
    assert match is not None
    offset = len(raw)
    raw += (
        b"xref\n7 1\nxxxxxxxxxx 00000 n \n"
        + f"trailer\n<< /Size 10 /Root 1 0 R /Prev {int(match[1])} >>\nstartxref\n{offset}\n%%EOF\n".encode()
    )
    _assert_reason(raw, "Malformed xref entries")


def _classic(prefix=b"", cycle=False, hybrid=False):
    data = bytearray(b"%PDF-1.7\n")
    offsets = {}
    for number, body in _objects().items():
        offsets[number] = len(data)
        data += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    companion = None
    if hybrid:
        companion = len(data)
        attributes = b"/Type /XRef /Size 11 /Index [0 0] /W [1 4 2] /Root 1 0 R"
        if cycle:
            attributes += b" /Prev 0000000000"
        data += b"10 0 obj\n" + _stream(b"", attributes) + b"\nendobj\n"
    pointer = len(data)
    data += prefix
    if hybrid and cycle:
        data = data.replace(b"/Prev 0000000000", f"/Prev {pointer:010d}".encode())
    data += b"xref\n0 8\n0000000000 65535 f \n"
    for number in range(1, 8):
        data += f"{offsets[number]:010d} 00000 n \n".encode()
    attrs = b"/Size 11 /Root 1 0 R"
    if companion is not None:
        attrs += f" /XRefStm {companion}".encode()
    if cycle and not hybrid:
        attrs += f" /Prev {pointer}".encode()
    return bytes(data) + b"trailer\n<< " + attrs + b" >>\n" + f"startxref\n{pointer}\n%%EOF\n".encode()


@pytest.mark.parametrize("prefix", [b"", b"\n", b"\r\n", b" \t\n% pointer comment\r\n"])
@pytest.mark.parametrize("kind", ["table", "stream", "hybrid"])
def test_canonical_xref_offsets_accept_valid_variants_and_reject_cycles(prefix, kind):
    build = (
        (lambda cycle: _pdf(prefix=prefix, cycle=cycle))
        if kind == "stream"
        else (lambda cycle: _classic(prefix, cycle, kind == "hybrid"))
    )
    if prefix:
        _assert_reason(build(False), "exact offset required")
        _assert_reason(build(True), "exact offset required")
        return
    pages = _parse(build(False))
    assert len(pages) == 2 and "Second page" in pages[1].text
    _assert_reason(build(True), "Circular cross-reference chain")


def test_verified_cached_object_avoids_header_io_but_still_checks_authority():
    class MeteredStream(io.BytesIO):
        operations = 0

        def read(self, *args):
            self.operations += 1
            return super().read(*args)

        def seek(self, *args):
            self.operations += 1
            return super().seek(*args)

    stream = MeteredStream(_pdf())
    reader = _PDFReader(stream, strict=True)
    ref = IndirectObject(7, 0, reader)
    first = reader.get_object(ref)
    before = stream.operations
    assert reader.get_object(ref) is first
    assert stream.operations == before
    reader._page_object_states[7] = (0, 1)
    with pytest.raises(PdfReadError, match="freed object"):
        reader.get_object(ref)
    reader._page_object_states[7] = (1, 1)
    with pytest.raises(PdfReadError, match="superseded generation"):
        reader.get_object(ref)


def test_unreadable_nested_xref_stream_preserves_the_actual_failure_reason():
    raw = _classic(hybrid=True).replace(b"/Type /XRef", b"/Type /Nope")
    _assert_reason(raw, "Unexpected type")


def _hybrid_compressed_page(*, generation=0, freed=False, newer_free=False):
    objects = _objects()
    page = objects.pop(3)
    objects[8] = _stream(b"3 0 " + page, b"/Type /ObjStm /N 1 /First 4")
    data = bytearray(b"%PDF-1.7\n")
    offsets = {}
    for number, body in objects.items():
        offsets[number] = len(data)
        data += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    companion = len(data)
    offsets[10] = companion
    payload = bytes([0 if freed else 2]) + (0 if freed else 8).to_bytes(4, "big") + bytes(2)
    data += b"10 0 obj\n" + _stream(payload, b"/Type /XRef /Size 11 /Index [3 1] /W [1 4 2]") + b"\nendobj\n"
    pointer = len(data)
    data += b"xref\n0 11\n0000000000 65535 f \n"
    for number in range(1, 11):
        if number in offsets:
            data += f"{offsets[number]:010d} 00000 n \n".encode()
        else:
            data += b"0000000000 00000 f \n"
    data += f"trailer\n<< /Size 11 /Root 1 0 R /XRefStm {companion} >>\nstartxref\n{pointer}\n%%EOF\n".encode()
    if generation:
        data = data.replace(b"[3 0 R 4 0 R]", b"[3 1 R 4 0 R]")
    if newer_free:
        update = len(data)
        data += f"xref\n3 1\n0000000000 00001 f \ntrailer\n<< /Size 11 /Root 1 0 R /Prev {pointer} >>\nstartxref\n{update}\n%%EOF\n".encode()
    return bytes(data)


def test_hybrid_companion_compressed_page_overrides_classic_free_placeholder():
    pages = _parse(_hybrid_compressed_page())
    assert [p.page_number for p in pages] == [1, 2]
    assert "First page" in pages[0].text and "Second page" in pages[1].text


@pytest.mark.parametrize(
    ("options", "reason"),
    [
        ({"freed": True}, "freed object"),
        ({"generation": 1}, "superseded generation"),
        ({"newer_free": True}, "freed object"),
    ],
)
def test_hybrid_preserves_free_generation_and_newer_revision_authority(options, reason):
    _assert_reason(_hybrid_compressed_page(**options), reason)


@pytest.mark.parametrize("nodes", [1, 2, 3, 65])
def test_xrefstm_cycles_fail_with_explicit_reason(nodes):
    raw = _classic(hybrid=True)
    match = re.search(rb"/XRefStm (\d+)", raw)
    assert match is not None
    companion = int(match[1])
    # Fixed-width placeholders preserve every object/xref offset.
    raw = raw.replace(b"/Index [0 0]", b"/XRefStm 0000000000 /Index [0 0]")
    main = raw.index(b"xref\n")
    raw = re.sub(rb"startxref\n\d+", f"startxref\n{main}".encode(), raw)
    first_target = companion if nodes == 1 else len(raw)
    raw = raw.replace(b"/XRefStm 0000000000", f"/XRefStm {first_target:010d}".encode())
    for i in range(nodes - 1):
        number = 11 + i
        attrs = b"/Type /XRef /Size 100 /Index [0 0] /W [1 4 2] /XRefStm 0000000000"
        block = f"{number} 0 obj\n".encode() + _stream(b"", attrs) + b"\nendobj\n"
        target = companion if i == nodes - 2 else len(raw) + len(block)
        raw += block.replace(b"0000000000", f"{target:010d}".encode())
    _assert_reason(raw, "Cross-reference nesting exceeds 64" if nodes == 65 else "Circular cross-reference chain")


@pytest.mark.parametrize("prefix", [b"\n", b"%wrong\n"])
def test_prev_exact_offset_does_not_recover_an_old_revision(prefix):
    raw = _pdf(prefix=prefix)
    match = re.search(rb"startxref\n(\d+)", raw)
    assert match is not None
    old = int(match[1])
    update = len(raw)
    raw += f"xref\n7 1\n0000000000 00001 f \ntrailer\n<< /Size 10 /Root 1 0 R /Prev {old} >>\nstartxref\n{update}\n%%EOF\n".encode()
    _assert_reason(raw, "exact offset required")


def test_duplicate_kids_is_rejected_even_when_count_matches():
    objects = _objects()
    objects[2] = objects[2].replace(b"4 0 R", b"3 0 R")
    _assert_reason(_pdf(objects), "Duplicate page object reference")


def test_same_page_number_with_nonlive_generation_is_rejected():
    objects = _objects()
    objects[2] = objects[2].replace(b"4 0 R", b"3 1 R")
    _assert_reason(_pdf(objects), "superseded generation")


def test_distinct_blank_pages_in_multilevel_tree_keep_order():
    objects = _objects()
    objects[2] = b"<< /Type /Pages /Kids [8 0 R] /Count 2 >>"
    objects[8] = b"<< /Type /Pages /Parent 2 0 R /Kids [3 0 R 4 0 R] /Count 2 >>"
    for number in (3, 4):
        objects[number] = objects[number].replace(b"/Parent 2 0 R", b"/Parent 8 0 R")
    objects[7] = b"null"
    pages = _parse(_pdf(objects))
    assert [p.page_number for p in pages] == [1, 2]
    assert "First page" in pages[0].text and pages[1].text == ""


def test_hybrid_companion_offset_must_be_exact():
    raw = _classic(hybrid=True)
    match = re.search(rb"/XRefStm (\d+)", raw)
    assert match is not None
    raw = raw[: match.start(1)] + str(int(match[1]) - 1).encode() + raw[match.end(1) :]
    _assert_reason(raw, "exact offset required")


def test_startxref_inside_an_object_number_is_not_an_exact_target():
    raw = _pdf()
    match = re.search(rb"startxref\n(\d+)", raw)
    assert match is not None
    offset = int(match[1])
    # Change the stream header to 19, then point into its second digit.
    raw = raw[:offset] + b"1" + raw[offset:]
    raw = re.sub(rb"startxref\n\d+", f"startxref\n{offset + 1}".encode(), raw)
    _assert_reason(raw, "exact token boundary required")


def _object_offset_pdf(*, corrupt=True, referenced=True):
    objects = _objects()
    objects[17] = objects.pop(7)
    if not corrupt or not referenced:
        objects[4] = objects[4].replace(b"/Contents 7 0 R", b"/Contents 17 0 R")
    data = bytearray(b"%PDF-1.7\n")
    offsets = {}
    for number, body in objects.items():
        offsets[number] = len(data)
        data += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    pointer = len(data)
    data += b"xref\n0 18\n0000000000 65535 f \n"
    for number in range(1, 18):
        offset = offsets.get(number)
        if number == 7 and corrupt:
            offset = offsets[17] + 1
        data += f"{offset:010d} 00000 n \n".encode() if offset is not None else b"0000000000 00000 f \n"
    return bytes(data) + f"trailer\n<< /Size 18 /Root 1 0 R >>\nstartxref\n{pointer}\n%%EOF\n".encode()


def test_object_xref_offset_inside_17_cannot_impersonate_7():
    _assert_reason(_object_offset_pdf(), "Object xref offset is not at a token boundary")
    pages = _parse(_object_offset_pdf(corrupt=False))
    assert len(pages) == 2 and "Second page" in pages[1].text


def _indirect_length_pdf(*, body=b"70", entries=None, ordinary_absent=False):
    objects = _objects()
    if body is not None:
        objects[8] = body
    if ordinary_absent:
        objects[11] = b"null"
        objects[4] = objects[4].replace(b"/Contents 7 0 R", b"/Contents 11 0 R")
    return _pdf(objects, entries).replace(b"/Length 70 /Type /XRef", b"/Length 8 0 R /Type /XRef")


def test_xref_stream_indirect_length_reads_a_valid_integer():
    pages = _parse(_indirect_length_pdf())
    assert len(pages) == 2 and "First page" in pages[0].text and "Second page" in pages[1].text


@pytest.mark.parametrize("body", [None, b"null", b"(70)", b"8 0 R", b"-1"])
def test_xref_stream_indirect_length_missing_or_noninteger_is_rejected(body):
    _assert_reason(_indirect_length_pdf(body=body), "Length requires one unambiguous integer object")


@pytest.mark.parametrize(
    ("entries", "reason"),
    [
        ({8: (0, 0, 1)}, "freed object"),
        ({8: (1, 1, 0)}, "offset does not identify"),
        ({8: (1, 1, 1)}, "superseded generation"),
    ],
)
def test_bootstrap_length_is_checked_against_authoritative_xref(entries, reason):
    _assert_reason(_indirect_length_pdf(entries=entries), reason)


def test_xref_stream_indirect_length_with_wrong_value_is_rejected():
    _assert_reason(_indirect_length_pdf(body=b"80"), "Unable to find 'endstream'")


def test_length_bootstrap_does_not_allow_other_absent_objects():
    _assert_reason(_indirect_length_pdf(ordinary_absent=True), "absent object")
