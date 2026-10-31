"""Parse the small Markdown-with-front-matter format used by specs/.

This parser intentionally supports only the keys the project needs. It has no
YAML dependency and fails closed when required provenance is missing.
"""

from __future__ import annotations

from pathlib import Path

from ..core.errors import SpecValidationError
from ..core.models import SpecDocument


def parse_spec_markdown(text: str, path: str = "") -> SpecDocument:
    """Parse one specification file.

    Expected front matter::

        ---
        source_id: spec:forecast-cost
        version: 2
        status: active
        title: ...
        ---
        body
    """

    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise SpecValidationError(f"{path}: missing front matter")

    end = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            end = index
            break
    if end is None:
        raise SpecValidationError(f"{path}: unterminated front matter")

    metadata: dict[str, str] = {}
    for line in lines[1:end]:
        if not line.strip():
            continue
        if ":" not in line:
            raise SpecValidationError(f"{path}: invalid front matter line: {line!r}")
        key, value = line.split(":", 1)
        metadata[key.strip()] = value.strip()

    body = "\n".join(lines[end + 1 :]).strip()
    source_id = metadata.get("source_id", "")
    title = metadata.get("title", "")
    status = metadata.get("status", "active")

    if not source_id:
        raise SpecValidationError(f"{path}: missing source_id")
    if not title:
        raise SpecValidationError(f"{path}: missing title")
    if not body:
        raise SpecValidationError(f"{path}: missing body")

    try:
        version = int(metadata.get("version", ""))
    except ValueError as exc:
        raise SpecValidationError(f"{path}: version must be an integer") from exc
    if version < 1:
        raise SpecValidationError(f"{path}: version must be >= 1")

    return SpecDocument(
        source_id=source_id,
        version=version,
        title=title,
        content=body,
        status=status,
        path=path,
        commit=metadata.get("commit", ""),
    )


def parse_spec_file(path: str | Path) -> SpecDocument:
    """Read and parse a specification file."""

    file_path = Path(path)
    return parse_spec_markdown(file_path.read_text(encoding="utf-8"), str(file_path))