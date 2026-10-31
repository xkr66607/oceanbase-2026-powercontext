"""Byte-level page-tree and xref regressions for the final closure."""

import io
import re

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DictionaryObject, NameObject, NumberObject

from tests.test_pdf_structure import _assert_reason, _objects, _parse, _pdf, _stream


@pytest.mark.parametrize("encrypted", [False, True])
@pytest.mark.parametrize("count", [1, 2])
def test_hidden_invalid_page_is_rejected_independently_of_count(encrypted, count):
    writer = PdfWriter()
    writer.add_blank_page(612, 792)
    writer.add_blank_page(612, 792)
    writer.pages[1][NameObject("/Contents")] = NumberObject(42)
    root_pages = writer.root_object["/Pages"]
    assert isinstance(root_pages, DictionaryObject)
    root_pages[NameObject("/Count")] = NumberObject(count)
    if encrypted:
        writer.encrypt("")
    output = io.BytesIO()
    writer.write(output)
    _assert_reason(output.getvalue(), "Page tree count|content reference does not resolve")


@pytest.mark.parametrize("encrypted", [False, True])
def test_valid_encrypted_or_plain_blank_pages_keep_order(encrypted):
    writer = PdfWriter()
    for _ in range(3):
        writer.add_blank_page(612, 792)
    if encrypted:
        writer.encrypt("")
    output = io.BytesIO()
    writer.write(output)
    assert [(p.page_number, p.text) for p in _parse(output.getvalue())] == [(1, ""), (2, ""), (3, "")]


@pytest.mark.parametrize("bad", [b"null", b"42", b"<< /Type /Bogus >>", b"<< >>"])
def test_kids_cannot_silently_skip_nonpages(bad):
    objects = _objects()
    objects[4] = bad
    objects[2] = objects[2].replace(b"/Count 2", b"/Count 1")
    _assert_reason(_pdf(objects), "Invalid page tree")


@pytest.mark.parametrize("count", [b"2.0", b"(2)", b"true", b"-1"])
def test_page_tree_count_is_a_nonnegative_integer(count):
    objects = _objects()
    objects[2] = objects[2].replace(b"/Count 2", b"/Count " + count)
    _assert_reason(_pdf(objects), "Page tree count")


def test_intermediate_count_is_validated():
    objects = _objects()
    objects[2] = b"<< /Type /Pages /Kids [8 0 R] /Count 2 >>"
    objects[8] = b"<< /Type /Pages /Parent 2 0 R /Kids [3 0 R 4 0 R] /Count 1 >>"
    _assert_reason(_pdf(objects), "Page tree count")


def _hybrid(kind=1, generation=0, bad_offset=False, indirect_length=False):
    data = bytearray(b"%PDF-1.7\n")
    offsets = {}
    objects = _objects()
    if indirect_length:
        objects[8] = b"7"
    for number, body in objects.items():
        offsets[number] = len(data)
        data += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    companion = len(data)
    payload = bytes([kind]) + (1 if bad_offset else offsets[7]).to_bytes(4, "big") + bytes(2)
    stream = _stream(payload, b"/Type /XRef /Size 11 /Index [7 1] /W [1 4 2]")
    if indirect_length:
        stream = stream.replace(b"/Length 7 ", b"/Length 8 0 R ")
    data += b"10 0 obj\n" + stream + b"\nendobj\n"
    main = len(data)
    data += b"xref\n0 11\n0000000000 65535 f \n"
    for number in range(1, 11):
        if number == 7:
            data += f"0000000000 {generation:05d} f \n".encode()
        elif number in offsets:
            data += f"{offsets[number]:010d} 00000 n \n".encode()
        else:
            data += b"0000000000 00000 f \n"
    return (
        bytes(data) + f"trailer\n<< /Size 11 /Root 1 0 R /XRefStm {companion} >>\nstartxref\n{main}\n%%EOF\n".encode()
    )


def test_hybrid_type1_overrides_free_placeholder_and_free_cache():
    pages = _parse(_hybrid())
    assert len(pages) == 2 and "Second page" in pages[1].text


def test_hybrid_length_uses_classic_integer_without_reader_initialization_attributeerror():
    pages = _parse(_hybrid(indirect_length=True))
    assert len(pages) == 2 and "Second page" in pages[1].text


@pytest.mark.parametrize("kind", [0, 3])
def test_hybrid_free_and_invalid_type_are_rejected(kind):
    _assert_reason(_hybrid(kind), "freed object|Unknown cross-reference entry type")


def test_hybrid_does_not_resurrect_a_deleted_generation():
    _assert_reason(_hybrid(generation=1), "Hybrid cross-reference generation conflict")


def test_hybrid_type1_bad_offset_is_not_recovered():
    _assert_reason(_hybrid(bad_offset=True), "offset does not identify")


def _incremental_lengths():
    objects = _objects()
    objects[8] = b"70"
    raw = _pdf(objects).replace(b"/Length 70 /Type /XRef", b"/Length 8 0 R /Type /XRef")
    match = re.search(rb"startxref\n(\d+)", raw)
    assert match is not None
    previous = int(match[1])
    length_offset = len(raw)
    raw += b"8 0 obj\n14\nendobj\n"
    offset = len(raw)
    payload = b"\x01" + length_offset.to_bytes(4, "big") + bytes(2) + b"\x01" + offset.to_bytes(4, "big") + bytes(2)
    attrs = f"/Type /XRef /Size 11 /Index [8 1 10 1] /W [1 4 2] /Root 1 0 R /Prev {previous}".encode()
    raw += b"10 0 obj\n" + _stream(payload, attrs).replace(b"/Length 14 ", b"/Length 8 0 R ") + b"\nendobj\n"
    return raw + f"startxref\n{offset}\n%%EOF\n".encode()


def test_indirect_length_uses_each_incremental_revision():
    pages = _parse(_incremental_lengths())
    assert len(pages) == 2 and "Second page" in pages[1].text


def test_main_xrefstm_is_explicitly_rejected_without_attributeerror():
    raw = _pdf().replace(b"/Type /XRef /Size", b"/Type /XRef /XRefStm 1 /Size")
    _assert_reason(raw, "Main xref stream must not contain /XRefStm")


def test_main_xrefstm_with_indirect_length_has_an_explicit_strict_policy():
    objects = _objects()
    objects[8] = b"7"
    objects[10] = _stream(bytes(7), b"/Type /XRef /Size 11 /Index [0 1] /W [1 4 2]").replace(
        b"/Length 7 ", b"/Length 8 0 R "
    )
    raw = _pdf(objects)
    companion = raw.index(b"10 0 obj")
    raw = raw.replace(b"/Type /XRef /Size 10", f"/Type /XRef /XRefStm {companion} /Size 10".encode())
    _assert_reason(raw, "Main xref stream must not contain /XRefStm")


def test_stream_length_malformed_name_fails_with_pdf_reason():
    raw = _pdf().replace(b"/Length 70 /Type", b"/Length /Bogus /Type")
    _assert_reason(raw, "Xref stream Length must be an integer or indirect reference")


def test_classic_invalid_type_flag_is_rejected():
    writer = PdfWriter()
    writer.add_blank_page(612, 792)
    output = io.BytesIO()
    writer.write(output)
    raw = output.getvalue().replace(b"00000 n", b"00000 z", 1)
    _assert_reason(raw, "Invalid classic cross-reference entry flag")


def test_generation_65535_is_free_and_never_live():
    _assert_reason(_pdf(entries={7: (1, 1, 65535)}), "Invalid live cross-reference generation")


def test_forward_prev_still_validates_the_target_section():
    raw = _pdf()
    match = re.search(rb"startxref\n(\d+)", raw)
    assert match is not None
    offset = int(match[1])
    forward = len(raw) + 100
    raw = raw.replace(b"/Type /XRef /Size", f"/Type /XRef /Prev {forward} /Size".encode())
    raw += b" " * (forward - len(raw)) + b"xref\n"
    _assert_reason(raw, "Classic cross-reference trailer is missing")
    assert offset < forward


def test_forward_prev_with_valid_sections_preserves_all_pages():
    # Linearized PDFs can point from the first xref to a physically later one.
    # Authority follows /Prev, not sorted byte offsets.
    data = bytearray(b"%PDF-1.7\n")
    main = len(data)
    data += b"xref\n0 1\n0000000000 65535 f \ntrailer\n<< /Size 10 /Root 1 0 R /Prev 0000000000 >>\n"
    offsets = {}
    for number, body in _objects().items():
        offsets[number] = len(data)
        data += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    previous = len(data)
    data = data.replace(b"/Prev 0000000000", f"/Prev {previous:010d}".encode())
    entries = {number: (1, offset, 0) for number, offset in offsets.items()}
    entries[9] = (1, previous, 0)
    payload = b"".join(
        bytes([k]) + a.to_bytes(4, "big") + b.to_bytes(2, "big")
        for k, a, b in (entries.get(n, (0, 0, 0)) for n in range(10))
    )
    data += b"9 0 obj\n" + _stream(payload, b"/Type /XRef /Size 10 /W [1 4 2]") + b"\nendobj\n"
    data += f"startxref\n{main}\n%%EOF\n".encode()
    pages = _parse(bytes(data))
    assert len(pages) == 2 and "Second page" in pages[1].text


def test_valid_input_is_readable_by_native_reader_too():
    assert len(PdfReader(io.BytesIO(_pdf()), strict=True).pages) == 2
