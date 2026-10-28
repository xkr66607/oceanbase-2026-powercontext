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

"""Branch-level capture for Pi session histories.

A Pi session archive is a UTF-8 JSONL file whose entries form a tree through
``id``/``parentId`` links. The selected leaf and its ancestors define one
history path, so a branch capture keeps every visible event of that path -
including the events a later compaction summary replaced - as its own captured
Source. Control entries keep their place in the tree without producing text.

The Connector only reports the events of the selected branch that were not
imported yet. Its progress lives in the Connector checkpoint, so a restarted
process resumes on the same branch and a rewritten history is refused instead
of overwriting persisted evidence.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

from pydantic import BaseModel, JsonValue

from powercontext.limits import MAX_SOURCE_ID_LENGTH
from powercontext.sources.connectors import ConnectorRunCompletion, ConnectorRunSession, ConnectorRunStatus
from powercontext.sources.definitions import AdapterSourceDefinition, SourceDefinition
from powercontext.sources.models import Source, SourceMaterialization
from powercontext.sources.projections import TEXT_EVIDENCE_PROJECTION_KEY, TextEvidence

PI_EVENT_SOURCE_NAME = "pi-event"
PI_EVENT_SOURCE_VERSION = "1"
PI_SESSION_CONNECTOR_NAME = "pi-session-history"
PI_SESSION_CONNECTOR_VERSION = "1"

_SESSION_HEADER_TYPE = "session"
_SESSION_VERSION = 3
_UTF8_BOM = "\ufeff"
_JSONL_LINE_BREAK = re.compile(r"\r\n|\r|\n")

_IDENTITY_PREFIX = "pi:"
_IDENTITY_SEPARATOR = ":"
_HASHED_IDENTITY_PREFIX = "pi-h:"

_CHECKPOINT_VERSION = 1

_MESSAGE_ENTRY = "message"
_COMPACTION_ENTRY = "compaction"
_BRANCH_SUMMARY_ENTRY = "branch_summary"
_CUSTOM_MESSAGE_ENTRY = "custom_message"

_TOOL_RESULT_ROLE = "toolResult"
_BASH_EXECUTION_ROLE = "bashExecution"
_SUMMARY_ROLES = frozenset({"branchSummary", "compactionSummary"})


class PiSessionInput(BaseModel):
    """One Pi session archive offered for branch-level capture."""

    content: bytes
    leaf_id: str | None = None


class PiEventInput(BaseModel):
    """One visible event of the selected Pi branch.

    The event keeps its complete original record so a citation can be resolved
    back to the exact input instead of to a summarized view of the session.
    """

    session_id: str
    event_id: str
    parent_id: str | None = None
    event_type: str
    role: str
    content: str
    record: dict[str, Any]


class PiEventSource(Source):
    """A captured Pi event that still describes its complete original record."""

    source_id: str
    session_id: str
    event_id: str
    parent_id: str | None = None
    event_type: str
    role: str
    content: str
    record: dict[str, Any]


def pi_event_source_id(session_id: str, event_id: str) -> str:
    """Build the stable, delimiter-safe identity of one Pi event.

    The identity is determined by the session id and the event id alone, so the
    same event keeps one addressable Source across branches and restarts. Both
    components are percent-encoded, which keeps the ``:`` separator from
    becoming ambiguous.

    >>> pi_event_source_id("session:one", "event/one")
    'pi:session%3Aone:event%2Fone'
    """

    identity = f"{_IDENTITY_PREFIX}{quote(session_id, safe='')}{_IDENTITY_SEPARATOR}{quote(event_id, safe='')}"
    if len(identity) <= MAX_SOURCE_ID_LENGTH:
        return identity
    return f"{_HASHED_IDENTITY_PREFIX}{_identity_digest(session_id, event_id)}"


def _identity_digest(session_id: str, event_id: str) -> str:
    """Digest one identity pair without letting the two components be ambiguous.

    The pair is encoded as a JSON array, so an id that contains a NUL or any
    other separator can never be read as a different pair of ids. The array is
    escaped to ASCII, which keeps the digest input encodable for every id a
    JSON session file can carry.

    >>> _identity_digest("a\\x00b", "c") == _identity_digest("a", "b\\x00c")
    False
    """

    encoded = json.dumps([session_id, event_id], ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def parse_pi_session(value: PiSessionInput, /) -> tuple[PiEventInput, ...]:
    """Parse one Pi session archive into the visible events of its branch.

    The archive is decoded, validated and resolved as a whole before any event
    is returned, so a malformed session never yields a partial result. The
    selected leaf and its ancestors define the history path, which is returned
    from the root to the leaf.

    >>> import json
    >>> header = {"type": "session", "version": 3, "id": "s1"}
    >>> record = {"type": "message", "id": "a", "parentId": None,
    ...           "message": {"role": "user", "content": "hello"}}
    >>> raw = "\\n".join(json.dumps(row) for row in (header, record)).encode()
    >>> [event.content for event in parse_pi_session(PiSessionInput(content=raw))]
    ['user: hello']
    """

    _, _, events = _parse_session(value.content, value.leaf_id)
    return events


class PiEventSourceAdapter:
    """Resolve and read the runtime's event-level Pi Source."""

    input_class = PiEventInput
    name = PI_EVENT_SOURCE_NAME
    source_class = PiEventSource

    async def resolve(self, value: PiEventInput, /) -> PiEventSource:
        source_id = pi_event_source_id(value.session_id, value.event_id)
        return PiEventSource(
            name=source_id,
            source_id=source_id,
            materialization=SourceMaterialization.CAPTURED,
            session_id=value.session_id,
            event_id=value.event_id,
            parent_id=value.parent_id,
            event_type=value.event_type,
            role=value.role,
            content=value.content,
            record=value.record,
        )

    async def read(self, source: PiEventSource, /) -> PiEventInput:
        return PiEventInput(
            session_id=source.session_id,
            event_id=source.event_id,
            parent_id=source.parent_id,
            event_type=source.event_type,
            role=source.role,
            content=source.content,
            record=source.record,
        )


class PiEventTextEvidenceProjection:
    """Expose one captured Pi event as standard textual evidence."""

    name = TEXT_EVIDENCE_PROJECTION_KEY.name
    version = TEXT_EVIDENCE_PROJECTION_KEY.version
    source_class = PiEventSource
    output_class: type[BaseModel] = TextEvidence

    def project(self, source: PiEventSource, /) -> TextEvidence:
        return TextEvidence(
            source_type=PI_EVENT_SOURCE_NAME,
            source_id=source.source_id,
            content=source.content,
            metadata={
                "session_id": source.session_id,
                "event_id": source.event_id,
                "parent_id": source.parent_id,
                "event_type": source.event_type,
                "role": source.role,
            },
        )


PI_EVENT_SOURCE_ADAPTER = PiEventSourceAdapter()
PI_EVENT_SOURCE_DEFINITION: SourceDefinition[PiEventInput, PiEventSource, PiEventInput] = AdapterSourceDefinition(
    PI_EVENT_SOURCE_ADAPTER,
    version=PI_EVENT_SOURCE_VERSION,
    projections=(PiEventTextEvidenceProjection(),),
)


@dataclass(frozen=True, slots=True)
class _ImportedEvents:
    """The events every captured session already imported, with their digests."""

    sessions: dict[str, dict[str, str]]


class PiSessionConnector:
    """Import the visible events of one Pi branch, incrementally.

    Every run parses the whole archive and the selected branch again, then
    submits only the events that were not imported yet. The checkpoint records
    the identity and a digest of every imported record, so a restarted process
    resumes on the same branch and a rewritten history is refused.
    """

    name = PI_SESSION_CONNECTOR_NAME
    version = PI_SESSION_CONNECTOR_VERSION
    source_definitions = frozenset({PI_EVENT_SOURCE_NAME})

    def __init__(self, path: str | Path, leaf_id: str | None = None) -> None:
        self._path = Path(path)
        self._leaf_id = leaf_id

    async def run(self, session: ConnectorRunSession, /) -> ConnectorRunCompletion:
        session_id, records, events = _parse_session(self._path.read_bytes(), self._leaf_id)
        imported = _decode_checkpoint(session.checkpoint)
        digests = dict(imported.sessions.get(session_id, {}))
        _verify_imported_history(digests, records)

        pending = [event for event in events if event.event_id not in digests]
        for event in pending:
            await session.submit(
                pi_event_source_id(event.session_id, event.event_id),
                PI_EVENT_SOURCE_NAME,
                event,
            )
        digests.update({event.event_id: _record_digest(event.record) for event in events})
        imported.sessions[session_id] = digests
        return ConnectorRunCompletion(
            status=ConnectorRunStatus.COMPLETE,
            checkpoint=_encode_checkpoint(imported),
        )


def _parse_session(
    content: bytes,
    leaf_id: str | None,
) -> tuple[str, dict[str, dict[str, Any]], tuple[PiEventInput, ...]]:
    """Decode one archive and resolve the visible events of the selected branch."""

    records = _decode_records(content)
    if not records:
        raise ValueError("Pi session must contain a session header")  # noqa: TRY003
    session_id = _session_id(records[0])
    entries = _session_entries(records[1:])
    chain = _branch_chain(entries, leaf_id)
    events = tuple(
        event
        for event in (_visible_event(session_id, entry_id, entries[entry_id]) for entry_id in chain)
        if event is not None
    )
    return session_id, entries, events


def _decode_records(content: bytes) -> list[dict[str, Any]]:
    """Decode every JSONL record of one archive, rejecting malformed input.

    A record ends at a carriage return or a line feed, which is what JSONL
    uses. Unicode line separators stay part of the record, so a message that
    carries one keeps its exact text instead of being split into two records.
    """

    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError("Pi session must be valid UTF-8") from error  # noqa: TRY003
    if text.startswith(_UTF8_BOM):
        text = text[len(_UTF8_BOM) :]

    records: list[dict[str, Any]] = []
    for number, line in enumerate(_JSONL_LINE_BREAK.split(text), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line, parse_constant=_reject_json_constant)
        except ValueError as error:
            raise ValueError(f"Pi session line {number} is not valid JSON") from error  # noqa: TRY003
        if not isinstance(record, dict):
            raise ValueError(f"Pi session line {number} must be a JSON object")  # noqa: TRY003, TRY004
        records.append(record)
    return records


def _reject_json_constant(name: str) -> Any:
    raise ValueError(f"Pi session contains the unsupported JSON constant {name}")  # noqa: TRY003


def _session_id(header: dict[str, Any]) -> str:
    """Validate the session header and return the session identity."""

    if header.get("type") != _SESSION_HEADER_TYPE:
        raise ValueError("Pi session must start with a session header")  # noqa: TRY003
    if header.get("version") != _SESSION_VERSION:
        raise ValueError(f"Pi session must declare version {_SESSION_VERSION}")  # noqa: TRY003
    session_id = header.get("id")
    if not isinstance(session_id, str) or not session_id.strip():
        raise ValueError("Pi session header must declare a non-empty session id")  # noqa: TRY003
    return session_id


def _session_entries(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Index every tree entry and reject an invalid parent or duplicate id.

    Every entry declares its parent. A null parent marks a root entry, and any
    other parent has to name an entry that already appeared in the archive.
    """

    entries: dict[str, dict[str, Any]] = {}
    for record in records:
        event_id = record.get("id")
        if not isinstance(event_id, str) or not event_id.strip():
            raise ValueError("Pi session entries must declare a non-empty id")  # noqa: TRY003
        if event_id in entries:
            raise ValueError(f"Pi session entry id {event_id!r} is duplicated")  # noqa: TRY003
        event_type = record.get("type")
        if not isinstance(event_type, str) or not event_type.strip():
            raise ValueError(f"Pi session entry {event_id!r} must declare a type")  # noqa: TRY003
        if "parentId" not in record:
            raise ValueError(f"Pi session entry {event_id!r} must declare a parent id")  # noqa: TRY003
        parent_id = record["parentId"]
        if parent_id is None:
            pass
        elif not isinstance(parent_id, str):
            raise ValueError(f"Pi session entry {event_id!r} has an invalid parent id")  # noqa: TRY003
        elif not parent_id:
            raise ValueError(f"Pi session entry {event_id!r} must use null to declare a root entry")  # noqa: TRY003
        elif parent_id not in entries:
            raise ValueError(f"Pi session entry {event_id!r} refers to the missing parent {parent_id!r}")  # noqa: TRY003
        entries[event_id] = record
    return entries


def _branch_chain(entries: dict[str, dict[str, Any]], leaf_id: str | None) -> tuple[str, ...]:
    """Resolve the ancestor chain of the selected leaf, from the root to the leaf."""

    if not entries:
        raise ValueError("Pi session must contain at least one entry")  # noqa: TRY003
    if leaf_id is None:
        leaf = next(reversed(entries))
    elif leaf_id in entries:
        leaf = leaf_id
    else:
        raise ValueError(f"Pi session has no entry {leaf_id!r}")  # noqa: TRY003

    chain: list[str] = []
    visited: set[str] = set()
    current = leaf
    while True:
        if current in visited:
            raise ValueError(f"Pi session entry {current!r} forms a cycle")  # noqa: TRY003
        visited.add(current)
        chain.append(current)
        parent_id = entries[current]["parentId"]
        if parent_id is None:
            break
        current = parent_id
    return tuple(reversed(chain))


def _visible_event(session_id: str, event_id: str, record: dict[str, Any]) -> PiEventInput | None:
    """Build the visible event of one entry, or None when it carries no body."""

    body = _visible_body(record)
    if body is None:
        return None
    role, text = body
    if not text:
        return None
    parent_id = record["parentId"]
    return PiEventInput(
        session_id=session_id,
        event_id=event_id,
        parent_id=parent_id,
        event_type=record["type"],
        role=role,
        content=f"{role}: {text}",
        record=record,
    )


def _visible_body(record: dict[str, Any]) -> tuple[str, str] | None:
    """Return the role and the visible body of one entry."""

    event_type = record["type"]
    if event_type == _MESSAGE_ENTRY:
        return _message_body(record.get("message"))
    if event_type in {_COMPACTION_ENTRY, _BRANCH_SUMMARY_ENTRY}:
        summary = record.get("summary")
        if not isinstance(summary, str):
            return None
        return event_type, summary
    if event_type == _CUSTOM_MESSAGE_ENTRY:
        text = _text_body(record.get("content"))
        return ("custom", text) if text else None
    return None


def _message_body(message: Any) -> tuple[str, str] | None:
    """Return the role and the visible body of one message entry."""

    if not isinstance(message, dict):
        return None
    role = message.get("role")
    if not isinstance(role, str) or not role:
        return None
    if role == _TOOL_RESULT_ROLE:
        return role, _tool_result_body(message)
    if role == _BASH_EXECUTION_ROLE:
        return role, _bash_execution_body(message)
    if role in _SUMMARY_ROLES:
        summary = message.get("summary")
        if not isinstance(summary, str) or not summary:
            return None
        return role, summary
    parts = _content_parts(message.get("content"))
    if not parts:
        return None
    return role, "\n".join(parts)


def _tool_result_body(message: dict[str, Any]) -> str:
    """Render one tool result as its marker and the complete tool output."""

    marker = f"[tool_result {_label(message.get('toolName'))} {_label(message.get('toolCallId'))}]"
    text = _text_body(message.get("content"))
    return f"{marker} {text}" if text else marker


def _bash_execution_body(message: dict[str, Any]) -> str:
    """Render one bash execution as its command and the complete output.

    The newline that separates the command from its output is part of the
    contract, so it stays in place when the output is empty or absent.
    """

    command = message.get("command")
    output = message.get("output")
    command_text = command if isinstance(command, str) else ""
    output_text = output if isinstance(output, str) else ""
    return f"$ {command_text}\n{output_text}"


def _content_parts(content: Any) -> list[str]:
    """Collect the visible text and tool call parts of one message content."""

    if isinstance(content, str):
        return [content] if content else []
    if not isinstance(content, list):
        return []
    parts: list[str] = []
    for block in content:
        if not isinstance(block, dict):
            continue
        block_type = block.get("type")
        if block_type == "text":
            text = block.get("text")
            if isinstance(text, str) and text:
                parts.append(text)
        elif block_type == "toolCall":
            parts.append(_tool_call_body(block))
    return parts


def _tool_call_body(block: dict[str, Any]) -> str:
    """Render one tool call as its marker and its compact sorted arguments."""

    marker = f"[tool_call {_label(block.get('name'))} {_label(block.get('id'))}]"
    arguments = block.get("arguments")
    if isinstance(arguments, dict):
        payload = json.dumps(arguments, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    elif isinstance(arguments, str):
        payload = arguments
    else:
        payload = "{}"
    return f"{marker} {payload}"


def _text_body(content: Any) -> str:
    """Join the visible text blocks of one content value."""

    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "text":
            continue
        text = block.get("text")
        if isinstance(text, str) and text:
            parts.append(text)
    return "\n".join(parts)


def _label(value: Any) -> str:
    """Render one optional identifier as a stable label."""

    return value if isinstance(value, str) else ""


def _record_digest(record: dict[str, Any]) -> str:
    """Digest one original record so a rewritten history can be detected."""

    encoded = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _decode_checkpoint(checkpoint: JsonValue | None) -> _ImportedEvents:
    """Decode the checkpoint that records the imported events of every session."""

    if checkpoint is None:
        return _ImportedEvents(sessions={})
    if not isinstance(checkpoint, dict):
        raise ValueError("Pi connector checkpoint must be a JSON object")  # noqa: TRY003, TRY004
    if checkpoint.get("version") != _CHECKPOINT_VERSION:
        raise ValueError("Pi connector checkpoint has an unsupported version")  # noqa: TRY003
    sessions = checkpoint.get("sessions")
    if not isinstance(sessions, dict):
        raise ValueError("Pi connector checkpoint must declare its imported sessions")  # noqa: TRY003, TRY004
    imported: dict[str, dict[str, str]] = {}
    for session_id, events in sessions.items():
        if not isinstance(session_id, str) or not isinstance(events, dict):
            raise ValueError("Pi connector checkpoint must map session ids to events")  # noqa: TRY003, TRY004
        digests: dict[str, str] = {}
        for event_id, digest in events.items():
            if not isinstance(event_id, str) or not isinstance(digest, str):
                raise ValueError("Pi connector checkpoint must map event ids to digests")  # noqa: TRY003, TRY004
            digests[event_id] = digest
        imported[session_id] = digests
    return _ImportedEvents(sessions=imported)


def _encode_checkpoint(imported: _ImportedEvents) -> dict[str, JsonValue]:
    """Encode the imported events and their record digests as a checkpoint."""

    return {
        "version": _CHECKPOINT_VERSION,
        "sessions": {session_id: dict(digests) for session_id, digests in imported.sessions.items()},
    }


def _verify_imported_history(
    digests: dict[str, str],
    records: dict[str, dict[str, Any]],
) -> None:
    """Refuse a history whose already imported events were rewritten or removed.

    A persisted event belongs to the session forever. It may still be present
    with the same record, but a rewritten record or a vanished entry both mean
    that the archive no longer describes the history that was captured.
    """

    for event_id, digest in digests.items():
        record = records.get(event_id)
        if record is None:
            raise ValueError(f"Pi event {event_id!r} disappeared from the session archive")  # noqa: TRY003
        if _record_digest(record) != digest:
            raise ValueError(f"Pi event {event_id!r} was rewritten after it was imported")  # noqa: TRY003


__all__ = [
    "PI_EVENT_SOURCE_ADAPTER",
    "PI_EVENT_SOURCE_DEFINITION",
    "PI_EVENT_SOURCE_NAME",
    "PI_EVENT_SOURCE_VERSION",
    "PI_SESSION_CONNECTOR_NAME",
    "PI_SESSION_CONNECTOR_VERSION",
    "PiEventInput",
    "PiEventSource",
    "PiEventSourceAdapter",
    "PiEventTextEvidenceProjection",
    "PiSessionConnector",
    "PiSessionInput",
    "parse_pi_session",
    "pi_event_source_id",
]
