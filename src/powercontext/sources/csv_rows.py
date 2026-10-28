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

"""Row-level capture for offline CSV documents.

A CSV document is read once, validated as a whole, and then exposed as one
captured Source per data row. Every row keeps its original column order and
raw string values, so a retrieval citation can be resolved back to the exact
record instead of to a whole file or to a shifting line number.
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterator
from urllib.parse import quote

from pydantic import BaseModel

from powercontext.limits import MAX_SOURCE_ID_LENGTH
from powercontext.sources.definitions import AdapterSourceDefinition, SourceDefinition
from powercontext.sources.models import Source, SourceMaterialization
from powercontext.sources.projections import TEXT_EVIDENCE_PROJECTION_KEY, TextEvidence

CSV_ROW_SOURCE_NAME = "csv-row"
CSV_ROW_SOURCE_VERSION = "1"

_IDENTITY_PREFIX = "csv:"
_IDENTITY_SEPARATOR = ":"
_UTF8_BOM = "\ufeff"


class CSVDocumentInput(BaseModel):
    """One offline CSV document offered for row-level capture."""

    document_id: str
    primary_key: str
    content: bytes


class CSVRowInput(BaseModel):
    """One validated CSV record in its original column order."""

    document_id: str
    primary_key: str
    primary_key_value: str
    columns: tuple[str, ...]
    values: tuple[str, ...]


class CSVRowSource(Source):
    """A captured CSV row that still describes its complete original record."""

    source_id: str
    document_id: str
    primary_key: str
    primary_key_value: str
    columns: tuple[str, ...]
    values: tuple[str, ...]


def csv_row_source_id(document_id: str, primary_key_value: str) -> str:
    """Build the stable, delimiter-safe identity of one CSV row.

    Both components are percent-encoded, so a document identifier and a key
    value can never collide across the ``:`` separator.

    >>> csv_row_source_id("doc:one", "key/one")
    'csv:doc%3Aone:key%2Fone'
    """

    _validate_document_id(document_id)
    _validate_primary_key_value(primary_key_value)
    identity = (
        f"{_IDENTITY_PREFIX}{quote(document_id, safe='')}{_IDENTITY_SEPARATOR}{quote(primary_key_value, safe='')}"
    )
    if len(identity) > MAX_SOURCE_ID_LENGTH:
        raise ValueError(f"CSV row source_id must not exceed {MAX_SOURCE_ID_LENGTH} characters")  # noqa: TRY003
    return identity


def parse_csv_document(value: CSVDocumentInput) -> tuple[CSVRowInput, ...]:
    """Parse one offline CSV document into its validated data rows.

    The whole document is decoded, parsed and validated before any row is
    returned, so a malformed document never yields a partial result.

    >>> rows = parse_csv_document(
    ...     CSVDocumentInput(document_id="airports", primary_key="id", content=b"id,name\\n1,East\\n")
    ... )
    >>> rows[0].primary_key_value, rows[0].values
    ('1', ('1', 'East'))
    """

    document_id = value.document_id
    primary_key = value.primary_key
    _validate_document_id(document_id)
    if not primary_key:
        raise ValueError("primary_key must not be empty")  # noqa: TRY003

    records = _read_records(_decode_utf8(value.content))
    header = next(records, None)
    if header is None:
        raise ValueError("CSV document must contain a header record")  # noqa: TRY003
    columns = _validate_header(header, primary_key)
    key_index = columns.index(primary_key)

    rows: list[CSVRowInput] = []
    seen_keys: set[str] = set()
    for record in records:
        if not record:
            # A completely empty physical record carries no field at all.
            continue
        if len(record) != len(columns):
            raise ValueError(  # noqa: TRY003
                f"CSV record has {len(record)} fields but the header declares {len(columns)}"
            )
        primary_key_value = record[key_index]
        if not primary_key_value.strip():
            raise ValueError("CSV primary key value must not be empty")  # noqa: TRY003
        if primary_key_value in seen_keys:
            raise ValueError(f"CSV primary key value {primary_key_value!r} is duplicated")  # noqa: TRY003
        seen_keys.add(primary_key_value)
        rows.append(
            CSVRowInput(
                document_id=document_id,
                primary_key=primary_key,
                primary_key_value=primary_key_value,
                columns=columns,
                values=tuple(record),
            )
        )
    return tuple(rows)


class CSVRowSourceAdapter:
    """Resolve and read the runtime's row-level CSV Source."""

    input_class = CSVRowInput
    name = CSV_ROW_SOURCE_NAME
    source_class = CSVRowSource

    async def resolve(self, value: CSVRowInput, /) -> CSVRowSource:
        source_id = csv_row_source_id(value.document_id, value.primary_key_value)
        return CSVRowSource(
            name=source_id,
            source_id=source_id,
            materialization=SourceMaterialization.CAPTURED,
            document_id=value.document_id,
            primary_key=value.primary_key,
            primary_key_value=value.primary_key_value,
            columns=value.columns,
            values=value.values,
        )

    async def read(self, source: CSVRowSource, /) -> CSVRowInput:
        return CSVRowInput(
            document_id=source.document_id,
            primary_key=source.primary_key,
            primary_key_value=source.primary_key_value,
            columns=source.columns,
            values=source.values,
        )


class CSVRowTextEvidenceProjection:
    """Expose one captured CSV row as standard textual evidence."""

    name = TEXT_EVIDENCE_PROJECTION_KEY.name
    version = TEXT_EVIDENCE_PROJECTION_KEY.version
    source_class = CSVRowSource
    output_class: type[BaseModel] = TextEvidence

    def project(self, source: CSVRowSource, /) -> TextEvidence:
        row = _row_mapping(source.columns, source.values)
        return TextEvidence(
            source_type=CSV_ROW_SOURCE_NAME,
            source_id=source.source_id,
            content=json.dumps(row, ensure_ascii=False, separators=(",", ":")),
            metadata={
                "document_id": source.document_id,
                "primary_key": source.primary_key,
                "primary_key_value": source.primary_key_value,
                "columns": list(source.columns),
                "row": row,
            },
        )


CSV_ROW_SOURCE_ADAPTER = CSVRowSourceAdapter()
CSV_ROW_SOURCE_DEFINITION: SourceDefinition[CSVRowInput, CSVRowSource, CSVRowInput] = AdapterSourceDefinition(
    CSV_ROW_SOURCE_ADAPTER,
    version=CSV_ROW_SOURCE_VERSION,
    projections=(CSVRowTextEvidenceProjection(),),
)


def _decode_utf8(content: bytes) -> str:
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError("CSV document must be valid UTF-8") from error  # noqa: TRY003
    if text.startswith(_UTF8_BOM):
        return text[len(_UTF8_BOM) :]
    return text


def _read_records(text: str) -> Iterator[list[str]]:
    """Yield every physical record, reporting malformed CSV as a ValueError."""

    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        yield from reader
    except csv.Error as error:
        raise ValueError(f"CSV document is malformed: {error}") from error  # noqa: TRY003


def _validate_header(header: list[str], primary_key: str) -> tuple[str, ...]:
    if not header:
        raise ValueError("CSV header must not be empty")  # noqa: TRY003
    for column in header:
        if not column.strip():
            raise ValueError("CSV header columns must not be blank")  # noqa: TRY003
    if len(set(header)) != len(header):
        raise ValueError("CSV header columns must be unique")  # noqa: TRY003
    if primary_key not in header:
        raise ValueError("primary_key must match one CSV header column exactly")  # noqa: TRY003
    return tuple(header)


def _validate_document_id(document_id: str) -> None:
    if not document_id:
        raise ValueError("document_id must not be empty")  # noqa: TRY003
    if document_id != document_id.strip():
        raise ValueError("document_id must not contain leading or trailing whitespace")  # noqa: TRY003


def _validate_primary_key_value(primary_key_value: str) -> None:
    if not primary_key_value:
        raise ValueError("primary_key_value must not be empty")  # noqa: TRY003
    if not primary_key_value.strip():
        raise ValueError("primary_key_value must not be blank")  # noqa: TRY003


def _row_mapping(columns: tuple[str, ...], values: tuple[str, ...]) -> dict[str, str]:
    if len(columns) != len(values):
        raise ValueError("CSV row columns and values must have the same length")  # noqa: TRY003
    return dict(zip(columns, values, strict=True))


__all__ = [
    "CSV_ROW_SOURCE_ADAPTER",
    "CSV_ROW_SOURCE_DEFINITION",
    "CSV_ROW_SOURCE_NAME",
    "CSV_ROW_SOURCE_VERSION",
    "CSVDocumentInput",
    "CSVRowInput",
    "CSVRowSource",
    "CSVRowSourceAdapter",
    "CSVRowTextEvidenceProjection",
    "csv_row_source_id",
    "parse_csv_document",
]
