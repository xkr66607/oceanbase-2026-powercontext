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

"""Observable behavior of branch-level Pi session capture."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from powercontext.sources import SourceDefinitionRegistry, TextEvidence
from powercontext.sources.pi_session import (
    PI_EVENT_SOURCE_DEFINITION,
    PI_EVENT_SOURCE_NAME,
    PI_EVENT_SOURCE_VERSION,
    PI_SESSION_CONNECTOR_NAME,
    PI_SESSION_CONNECTOR_VERSION,
    PiEventInput,
    PiEventSource,
    PiSessionConnector,
    PiSessionInput,
    parse_pi_session,
    pi_event_source_id,
)
from powercontext.sources.projections import TEXT_EVIDENCE_PROJECTION_KEY


def _archive(*records: dict[str, Any], session_id: str = "s1") -> bytes:
    header = {"type": "session", "version": 3, "id": session_id}
    return ("\n".join(json.dumps(row) for row in (header, *records))).encode()


def _message(event_id: str, parent_id: str | None, role: str, content: Any) -> dict[str, Any]:
    return {
        "type": "message",
        "id": event_id,
        "parentId": parent_id,
        "message": {"role": role, "content": content},
    }


def _parse(content: bytes, leaf_id: str | None = None) -> tuple[PiEventInput, ...]:
    return parse_pi_session(PiSessionInput(content=content, leaf_id=leaf_id))


def test_default_leaf_selects_the_last_entry() -> None:
    events = _parse(
        _archive(
            _message("a", None, "user", "first"),
            _message("b", "a", "assistant", "second"),
        )
    )
    assert [event.event_id for event in events] == ["a", "b"]
    assert [event.content for event in events] == ["user: first", "assistant: second"]


def test_explicit_leaf_selects_its_own_branch() -> None:
    content = _archive(
        _message("root", None, "user", "shared"),
        _message("left", "root", "assistant", "left"),
        _message("right", "root", "assistant", "right"),
    )
    assert [event.event_id for event in _parse(content, "left")] == ["root", "left"]
    assert [event.event_id for event in _parse(content, "right")] == ["root", "right"]


def test_control_entries_keep_the_chain_without_producing_text() -> None:
    events = _parse(
        _archive(
            _message("a", None, "user", "request"),
            {"type": "thinking_level_change", "id": "b", "parentId": "a"},
            {"type": "model_change", "id": "c", "parentId": "b", "modelId": "gpt"},
            _message("d", "c", "assistant", "answer"),
        )
    )
    assert [event.event_id for event in events] == ["a", "d"]
    assert events[1].parent_id == "c"
    assert events[1].event_type == "message"


def test_compaction_keeps_the_events_before_it() -> None:
    events = _parse(
        _archive(
            _message("a", None, "user", "original request"),
            {"type": "compaction", "id": "b", "parentId": "a", "summary": "summary of a"},
            {"type": "branch_summary", "id": "c", "parentId": "b", "summary": "branch of a"},
            _message("d", "c", "assistant", "later"),
        )
    )
    assert [event.content for event in events] == [
        "user: original request",
        "compaction: summary of a",
        "branch_summary: branch of a",
        "assistant: later",
    ]
    assert [event.event_type for event in events] == ["message", "compaction", "branch_summary", "message"]
    assert [event.role for event in events] == ["user", "compaction", "branch_summary", "assistant"]


def test_tool_call_arguments_are_compact_sorted_and_unicode_safe() -> None:
    events = _parse(
        _archive(
            _message(
                "a",
                None,
                "assistant",
                [
                    {"type": "thinking", "thinking": "private reasoning"},
                    {"type": "toolCall", "name": "read", "id": "call-1", "arguments": {"path": "a.txt", "n": 2}},
                ],
            )
        )
    )
    assert events[0].content == 'assistant: [tool_call read call-1] {"n":2,"path":"a.txt"}'


def test_tool_call_arguments_keep_unicode_unescaped() -> None:
    events = _parse(
        _archive(
            _message(
                "a",
                None,
                "assistant",
                [{"type": "toolCall", "name": "写", "id": "call-1", "arguments": {"路径": "北京.txt"}}],
            )
        )
    )
    assert events[0].content == 'assistant: [tool_call 写 call-1] {"路径":"北京.txt"}'


def test_tool_result_keeps_the_complete_output() -> None:
    output = "x" * 50_000
    events = _parse(
        _archive({
            "type": "message",
            "id": "a",
            "parentId": None,
            "message": {
                "role": "toolResult",
                "toolName": "read",
                "toolCallId": "call-1",
                "content": [{"type": "text", "text": output}],
            },
        })
    )
    assert events[0].content == f"toolResult: [tool_result read call-1] {output}"
    assert len(events[0].content) == len(output) + len("toolResult: [tool_result read call-1] ")


def test_bash_execution_renders_command_and_output() -> None:
    events = _parse(
        _archive({
            "type": "message",
            "id": "a",
            "parentId": None,
            "message": {"role": "bashExecution", "command": "printf result", "output": "result"},
        })
    )
    assert events[0].content == "bashExecution: $ printf result\nresult"
    assert events[0].role == "bashExecution"


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        (
            {"role": "bashExecution", "command": "printf result", "output": "result"},
            "bashExecution: $ printf result\nresult",
        ),
        ({"role": "bashExecution", "command": "true", "output": ""}, "bashExecution: $ true\n"),
        ({"role": "bashExecution", "command": "true"}, "bashExecution: $ true\n"),
        (
            {"role": "bashExecution", "command": "printf a\nprintf b", "output": "first\nsecond\n"},
            "bashExecution: $ printf a\nprintf b\nfirst\nsecond\n",
        ),
    ],
)
def test_bash_execution_always_separates_the_command_from_its_output(
    message: dict[str, Any],
    expected: str,
) -> None:
    events = _parse(_archive({"type": "message", "id": "a", "parentId": None, "message": message}))
    assert events[0].content == expected


def test_a_null_parent_declares_a_root_entry() -> None:
    events = _parse(_archive(_message("a", None, "user", "root")))
    assert events[0].parent_id is None


@pytest.mark.parametrize("parent", ["", "missing", 7, ["a"]])
def test_an_invalid_parent_id_is_rejected(parent: Any) -> None:
    with pytest.raises(ValueError):
        _parse(_archive({"type": "message", "id": "a", "parentId": parent, "message": {"role": "user"}}))
    with pytest.raises(ValueError):
        _parse(
            _archive(
                {"type": "message", "id": "a", "parentId": parent, "message": {"role": "user"}},
                _message("b", "a", "assistant", "child"),
            )
        )


def test_a_missing_parent_id_field_is_rejected() -> None:
    with pytest.raises(ValueError):
        _parse(_archive({"type": "message", "id": "a", "message": {"role": "user", "content": "x"}}))
    with pytest.raises(ValueError):
        _parse(
            _archive(
                {"type": "message", "id": "a", "message": {"role": "user", "content": "x"}},
                _message("b", "a", "assistant", "child"),
            )
        )


def test_a_forward_reference_to_a_later_entry_is_rejected() -> None:
    with pytest.raises(ValueError):
        _parse(
            _archive(
                _message("a", "b", "user", "child"),
                _message("b", None, "assistant", "parent"),
            )
        )


def test_a_control_entry_keeps_its_declared_parent() -> None:
    events = _parse(
        _archive(
            _message("a", None, "user", "request"),
            {"type": "thinking_level_change", "id": "b", "parentId": "a"},
            _message("c", "b", "assistant", "answer"),
        )
    )
    assert events[1].event_id == "c"
    assert events[1].parent_id == "b"


def test_custom_message_renders_visible_text_only() -> None:
    events = _parse(
        _archive({
            "type": "custom_message",
            "id": "a",
            "parentId": None,
            "content": [
                {"type": "image", "data": "ignored", "mimeType": "image/png"},
                {"type": "text", "text": "Custom evidence"},
            ],
        })
    )
    assert events[0].content == "custom: Custom evidence"
    assert events[0].role == "custom"
    assert events[0].event_type == "custom_message"


def test_image_and_thinking_blocks_never_reach_the_body() -> None:
    events = _parse(
        _archive(
            _message(
                "a",
                None,
                "assistant",
                [
                    {"type": "image", "data": "ignored"},
                    {"type": "thinking", "thinking": "ignored"},
                    {"type": "text", "text": "Answer"},
                ],
            )
        )
    )
    assert events[0].content == "assistant: Answer"


def test_message_blocks_are_joined_by_newlines() -> None:
    events = _parse(
        _archive(
            _message(
                "a",
                None,
                "assistant",
                [
                    {"type": "text", "text": "first"},
                    {"type": "toolCall", "name": "read", "id": "call-1", "arguments": {}},
                    {"type": "text", "text": "second"},
                ],
            )
        )
    )
    assert events[0].content == "assistant: first\n[tool_call read call-1] {}\nsecond"


def test_events_without_a_visible_body_are_ignored() -> None:
    events = _parse(
        _archive(
            _message("a", None, "system", ""),
            _message("b", "a", "user", "visible"),
        )
    )
    assert [event.event_id for event in events] == ["b"]


@pytest.mark.parametrize(
    "records",
    [
        (_message("a", "missing", "user", "x"),),
        (_message("a", "a", "user", "x"),),
        (_message("a", None, "user", "x"), _message("a", None, "user", "y")),
    ],
)
def test_invalid_graphs_are_rejected_atomically(records: tuple[dict[str, Any], ...]) -> None:
    with pytest.raises(ValueError):
        _parse(_archive(*records))
    with pytest.raises(ValueError):
        _parse(_archive(*records), "a")


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"{}\n",
        b"[]\n",
        b"null\n",
        b"\xff",
        b'{"type":"session","version":2,"id":"x"}\n',
        b'{"type":"session","version":3,"id":""}\n',
        b'{"type":"session","version":3}\n',
        b'{"type":"session","version":3,"id":"x"}\n{"type":"message","id":"a","parentId":null}\nnot json\n',
        b'{"type":"session","version":3,"id":"x"}\n[]\n',
        b'{"type":"session","version":3,"id":"x"}\n{"type":"message","id":"","parentId":null}\n',
    ],
)
def test_invalid_archives_are_rejected(raw: bytes) -> None:
    with pytest.raises(ValueError):
        _parse(raw)


def test_entries_without_a_visible_body_are_not_errors() -> None:
    assert _parse(_archive(_message("a", None, "system", ""))) == ()
    assert _parse(_archive({"type": "message", "id": "a", "parentId": None})) == ()


def test_a_missing_leaf_is_rejected() -> None:
    content = _archive(_message("a", None, "user", "x"))
    with pytest.raises(ValueError):
        _parse(content, "absent")


def test_a_bom_is_accepted() -> None:
    content = b"\xef\xbb\xbf" + _archive(_message("a", None, "user", "x"))
    assert _parse(content)[0].content == "user: x"


def test_source_identity_is_stable_and_collision_free() -> None:
    assert pi_event_source_id("session:one", "event/one") == "pi:session%3Aone:event%2Fone"
    assert pi_event_source_id("session:one", "event/one") == pi_event_source_id("session:one", "event/one")
    assert pi_event_source_id("session:one", "a") != pi_event_source_id("session:one", "b")
    assert pi_event_source_id("a:b", "c") != pi_event_source_id("a", "b:c")


def test_source_identity_stays_within_the_supported_length() -> None:
    identity = pi_event_source_id("s" * 200, "e" * 200)
    assert len(identity) <= 256
    assert identity != pi_event_source_id("s" * 200, "e" * 199 + "f")


def test_long_identities_never_collide_through_the_digest() -> None:
    session = "a" * 260
    first = pi_event_source_id(session + "\x00b", "c")
    second = pi_event_source_id(session, "b\x00c")
    assert first != second
    assert len(first) <= 256
    assert len(second) <= 256


def test_digest_identities_do_not_collide_across_ambiguous_splits() -> None:
    session = "s" * 300
    identities = {
        pi_event_source_id(session + "\x00", "b"),
        pi_event_source_id(session, "\x00b"),
        pi_event_source_id(session + "x", "b"),
        pi_event_source_id(session, "xb"),
        pi_event_source_id(session + "\x00b", "c"),
        pi_event_source_id(session, "b\x00c"),
    }
    assert len(identities) == 6


@pytest.mark.parametrize("separator", ["\u2028", "\u2029", "\u0085"])
@pytest.mark.parametrize("terminator", ["\n", "\r\n"])
def test_unicode_line_separators_inside_a_record_are_preserved(separator: str, terminator: str) -> None:
    header = {"type": "session", "version": 3, "id": "s1"}
    record = _message("a", None, "user", f"hello{separator}world")
    raw = (terminator.join(json.dumps(row, ensure_ascii=False) for row in (header, record)) + terminator).encode()
    events = _parse(raw)
    assert [event.content for event in events] == [f"user: hello{separator}world"]
    assert events[0].record["message"]["content"] == f"hello{separator}world"


def test_projection_keeps_the_event_identity_and_body() -> None:
    events = _parse(_archive(_message("a", None, "user", "hello")))
    registry = SourceDefinitionRegistry((PI_EVENT_SOURCE_DEFINITION,))
    source = asyncio.run(registry.resolve(events[0]))
    evidence = TextEvidence.model_validate(registry.project(source, TEXT_EVIDENCE_PROJECTION_KEY))
    assert isinstance(source, PiEventSource)
    assert evidence.source_type == PI_EVENT_SOURCE_NAME
    assert evidence.source_id == source.name == source.source_id
    assert evidence.content == "user: hello"
    assert evidence.metadata == {
        "session_id": "s1",
        "event_id": "a",
        "parent_id": None,
        "event_type": "message",
        "role": "user",
    }


def test_read_returns_the_complete_original_record() -> None:
    records = (
        _message("a", None, "user", "hello"),
        {
            "type": "message",
            "id": "b",
            "parentId": "a",
            "timestamp": "2024-12-03T14:00:00.000Z",
            "message": {"role": "assistant", "content": [{"type": "text", "text": "hi"}], "model": "m"},
        },
    )
    events = _parse(_archive(*records))
    registry = SourceDefinitionRegistry((PI_EVENT_SOURCE_DEFINITION,))
    for event in events:
        source = asyncio.run(registry.resolve(event))
        assert asyncio.run(registry.read(source)) == event
    assert events[1].record == records[1]


def test_the_source_and_connector_declare_the_documented_identity() -> None:
    assert PI_EVENT_SOURCE_NAME == "pi-event"
    assert PI_EVENT_SOURCE_VERSION == "1"
    assert PI_SESSION_CONNECTOR_NAME == "pi-session-history"
    assert PI_SESSION_CONNECTOR_VERSION == "1"
    connector = PiSessionConnector("session.jsonl")
    assert connector.name == PI_SESSION_CONNECTOR_NAME
    assert connector.version == PI_SESSION_CONNECTOR_VERSION
    assert connector.source_definitions == frozenset({PI_EVENT_SOURCE_NAME})
