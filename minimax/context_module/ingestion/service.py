"""Specification ingestion with explicit version replacement semantics."""

from __future__ import annotations

from ..core.errors import SpecValidationError, SpecVersionConflict
from ..core.models import SpecDocument, SpecVersion
from ..core.ports import SpecStore


class SpecIngestionService:
    """Validate and ingest one specification version.

    The service does not use content hashes as document identity. The stable
    natural key is ``SpecDocument.source_id``; a newer version replaces the
    active pointer while old versions remain auditable.
    """

    def __init__(self, store: SpecStore) -> None:
        self._store = store

    def ingest(self, document: SpecDocument) -> SpecVersion:
        if not document.source_id.strip():
            raise SpecValidationError("source_id is required")
        if document.version < 1:
            raise SpecValidationError("version must be >= 1")
        if not document.content.strip():
            raise SpecValidationError("content is required")

        active = self._store.get_active(document.source_id)
        if active is not None and document.version <= active.version:
            raise SpecVersionConflict(
                f"{document.source_id}: new version {document.version} "
                f"must be greater than active version {active.version}"
            )
        return self._store.replace_active(document)