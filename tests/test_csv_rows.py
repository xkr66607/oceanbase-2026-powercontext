# Copyright (c) 2026 OceanBase.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
# http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Observable behavior of row-level CSV capture."""

from __future__ import annotations

import asyncio
import json

import pytest

from powercontext.sources import (
    SourceDefinitionRegistry,
    TextEvidence,
    manifest_for_definition,
    project_source_for_transport,
)
from powercontext.sources.csv_rows import (
    CSV_ROW_SOURCE_DEFINITION,
    CSVDocumentInput,
    CSVRowInput,
    CSVRowSource,
    csv_row_source_id,
    parse_csv_document,
)
from powercontext.sources.projections import TEXT_EVIDENCE_PROJECTION_KEY


def _parse(content: bytes, *, document_id: str = "doc", primary_key: str = "id") -> tuple[CSVRowInput, ...]:
    return parse_csv_document(CSVDocumentInput(document_id=document_id, primary_key=primary_key, content=content))


def test_bom_multiline_fields_and_escaped_quotes_survive_verbatim() -> None:
    rows = _parse(
        b'\xef\xbb\xbf" id ",name,note\r\n001,"Airport, East","first line\r\nsecond ""quoted"" line"\r\n',
        primary_key=" id ",
    )
    assert len(rows) == 1
    assert rows[0].columns == (" id ", "name", "note")
    assert rows[0].values == ("001", "Airport, East", 'first line\r\nsecond "quoted" line')
    assert rows[0].primary_key_value == "001"


def test_header_only_document_is_valid_and_empty_document_is_not() -> None:
    assert _parse(b"id,name\n") == ()
    assert _parse(b"id,name\n\n") == ()
    with pytest.raises(ValueError):
        _parse(b"")


def test_values_keep_their_original_type_representation() -> None:
    rows = _parse(b"id,count,flag,empty\n1,007,true,\n")
    assert rows[0].values == ("1", "007", "true", "")
    assert all(isinstance(value, str) for value in rows[0].values)


def test_unicode_and_special_characters_are_not_escaped_in_the_projection() -> None:
    rows = _parse('id,name\n1,北京 "机场"\n'.encode())
    registry = SourceDefinitionRegistry((CSV_ROW_SOURCE_DEFINITION,))
    source = asyncio.run(registry.resolve(rows[0]))
    assert isinstance(source, CSVRowSource)
    evidence = TextEvidence.model_validate(registry.project(source, TEXT_EVIDENCE_PROJECTION_KEY))
    assert evidence.content == '{"id":"1","name":"北京 \\"机场\\""}'
    assert "北京" in evidence.content
    assert evidence.metadata["row"] == {"id": "1", "name": '北京 "机场"'}


def test_column_order_is_preserved_in_the_projected_object() -> None:
    rows = _parse(b"id,name,city\n1,Airport,Beijing\n")
    registry = SourceDefinitionRegistry((CSV_ROW_SOURCE_DEFINITION,))
    source = asyncio.run(registry.resolve(rows[0]))
    evidence = TextEvidence.model_validate(registry.project(source, TEXT_EVIDENCE_PROJECTION_KEY))
    row = evidence.metadata["row"]
    assert isinstance(row, dict)
    assert list(row) == ["id", "name", "city"]
    assert evidence.content == '{"id":"1","name":"Airport","city":"Beijing"}'
    assert evidence.metadata["columns"] == ["id", "name", "city"]


def test_surrounding_spaces_are_preserved_and_must_match_the_primary_key_exactly() -> None:
    rows = _parse(b" id ,name\n key ,first\n", primary_key=" id ")
    assert rows[0].primary_key_value == " key "
    assert rows[0].values == (" key ", "first")
    with pytest.raises(ValueError):
        _parse(b" id ,name\n key ,first\n", primary_key="id")


@pytest.mark.parametrize(
    ("content", "primary_key"),
    [
        (b"", "id"),
        (b"id,name\n1,one\n1,duplicate\n", "id"),
        (b"id,name\n,empty-key\n", "id"),
        (b"id,name\n   ,blank-key\n", "id"),
        (b"id,name\n1\n", "id"),
        (b"id,name\n1,one,extra\n", "id"),
        (b"id,id\n1,2\n", "id"),
        (b",name\n1,one\n", "id"),
        (b" \t,name\n1,one\n", "id"),
        (b"id,name\n\xff,invalid utf-8\n", "id"),
        (b'id,name\n1,"unclosed\n', "id"),
        (b'id,name\n1,"a"b\n', "id"),
        (b"id,name\n1,one\n", "missing"),
    ],
)
def test_invalid_documents_fail_without_partial_rows(content: bytes, primary_key: str) -> None:
    with pytest.raises(ValueError):
        _parse(content, primary_key=primary_key)


def test_a_late_invalid_record_discards_the_whole_document() -> None:
    with pytest.raises(ValueError):
        _parse(b"id,name\n1,one\n2\n")


def test_document_identity_must_be_bounded_and_trimmed() -> None:
    with pytest.raises(ValueError):
        _parse(b"id,name\n1,one\n", document_id=" doc ")
    with pytest.raises(ValueError):
        _parse(b"id,name\n1,one\n", document_id="")
    with pytest.raises(ValueError):
        csv_row_source_id(" doc ", "key")
    with pytest.raises(ValueError):
        csv_row_source_id("", "key")


def test_source_identity_is_stable_and_delimiter_safe() -> None:
    assert csv_row_source_id("doc:one", "key/one") == "csv:doc%3Aone:key%2Fone"
    assert csv_row_source_id("doc:one", "key/one") != csv_row_source_id("doc:two", "key/one")
    assert csv_row_source_id("doc:one", "key/one") != csv_row_source_id("doc:one", "key:one")
    assert csv_row_source_id("doc", "a b") == "csv:doc:a%20b"


def test_source_identity_length_is_bounded() -> None:
    at_limit = csv_row_source_id("doc", "k" * 248)
    assert len(at_limit) == 256
    with pytest.raises(ValueError):
        csv_row_source_id("doc", "k" * 249)
    with pytest.raises(ValueError):
        csv_row_source_id("doc", "x" * 260)


def test_read_returns_the_original_record() -> None:
    rows = _parse(b"id,name\n1,Airport\n")
    registry = SourceDefinitionRegistry((CSV_ROW_SOURCE_DEFINITION,))
    source = asyncio.run(registry.resolve(rows[0]))
    assert asyncio.run(registry.read(source)) == rows[0]


def test_projection_metadata_holds_exactly_the_documented_keys() -> None:
    rows = _parse(b"id,name\n1,Airport\n")
    registry = SourceDefinitionRegistry((CSV_ROW_SOURCE_DEFINITION,))
    source = asyncio.run(registry.resolve(rows[0]))
    assert isinstance(source, CSVRowSource)
    evidence = TextEvidence.model_validate(registry.project(source, TEXT_EVIDENCE_PROJECTION_KEY))
    assert set(evidence.metadata) == {
        "document_id",
        "primary_key",
        "primary_key_value",
        "columns",
        "row",
    }
    assert evidence.source_type == "csv-row"
    assert evidence.source_id == source.source_id == source.name
    assert evidence.content == json.dumps({"id": "1", "name": "Airport"}, ensure_ascii=False, separators=(",", ":"))


def test_manifest_and_transport_keep_the_row_identity_and_projection() -> None:
    rows = _parse(b"id,name\n1,Airport\n")
    registry = SourceDefinitionRegistry((CSV_ROW_SOURCE_DEFINITION,))
    source = asyncio.run(registry.resolve(rows[0]))
    manifest = manifest_for_definition(CSV_ROW_SOURCE_DEFINITION)
    observation = project_source_for_transport(registry, source)
    evidence = TextEvidence.model_validate(observation.projection(TEXT_EVIDENCE_PROJECTION_KEY))
    assert manifest.name == "csv-row"
    assert manifest.version == "1"
    assert observation.name == "csv:doc:1"
    assert observation.source_type == "csv-row"
    assert evidence.content == '{"id":"1","name":"Airport"}'
