"""In-memory reference adapters for unit tests and local smoke checks.

These are deliberately not production adapters. They implement the same ports
as the future SeekDB adapter so the context module can be exercised without a
database, while making the replacement semantics explicit.
"""

from __future__ import annotations

from dataclasses import replace

from ...core.models import SourceRef, SpecDocument, SpecVersion


class InMemorySpecStore:
    """Versioned spec store with one active version per source_id."""

    def __init__(self) -> None:
        self._versions: dict[str, dict[int, SpecDocument]] = {}
        self._active: dict[str, int] = {}

    def replace_active(self, document: SpecDocument) -> SpecVersion:
        versions = self._versions.setdefault(document.source_id, {})
        current = self._active.get(document.source_id)
        if current is not None:
            old = versions[current]
            versions[current] = replace(old, status="superseded")
        stored = replace(document, status="active")
        versions[stored.version] = stored
        self._active[stored.source_id] = stored.version
        return SpecVersion(
            source_id=stored.source_id,
            version=stored.version,
            status=stored.status,
            content_hash=stored.content_hash,
            path=stored.path,
            commit=stored.commit,
        )

    def get_active(self, source_id: str) -> SpecDocument | None:
        version = self._active.get(source_id)
        if version is None:
            return None
        return self._versions[source_id][version]

    def get_version(self, source_id: str, version: int) -> SpecDocument | None:
        return self._versions.get(source_id, {}).get(version)

    def list_versions(self, source_id: str) -> list[SpecVersion]:
        versions = self._versions.get(source_id, {})
        return [
            SpecVersion(
                source_id=doc.source_id,
                version=doc.version,
                status=doc.status,
                content_hash=doc.content_hash,
                path=doc.path,
                commit=doc.commit,
            )
            for doc in sorted(versions.values(), key=lambda item: item.version, reverse=True)
        ]


class InMemorySourceIndex:
    """Small substring index standing in for SeekDB code/test retrieval."""

    def __init__(self) -> None:
        self._rows: list[tuple[SourceRef, str]] = []

    def add(self, reference: SourceRef, excerpt: str) -> None:
        if reference.source_type not in {"code", "test"}:
            raise ValueError("source index only accepts code/test references")
        self._rows.append((reference, excerpt))

    def find(self, source_type: str, query: str, limit: int = 8) -> list[tuple[SourceRef, str]]:
        import re

        needle = query.lower().strip()
        tokens = [token for token in re.split(r"[^a-z0-9_]+", needle) if len(token) >= 3]

        def matches(reference: SourceRef, excerpt: str) -> bool:
            haystack = f"{reference.path} {excerpt}".lower()
            if not tokens:
                return True
            return any(token in haystack for token in tokens)

        matched = [
            (reference, excerpt, sum(token in f"{reference.path} {excerpt}".lower() for token in tokens))
            for reference, excerpt in self._rows
            if reference.source_type == source_type and matches(reference, excerpt)
        ]
        matched.sort(key=lambda item: (item[2], item[0].score or 0.0), reverse=True)
        return [(reference, excerpt) for reference, excerpt, _ in matched[: max(1, limit)]]