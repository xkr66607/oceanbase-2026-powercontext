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

"""Boundary behaviour of the Context Pack wire contract."""

from __future__ import annotations

import base64
import hashlib
import json

import pytest

from powercontext.builtin.runtime.context_pack import (
    DELTA_SCHEMA,
    PACK_SCHEMA,
    ContextPack,
    ContextPackDelta,
    ContextPackError,
    apply_context_pack_delta,
)

ITEMS = (b"alpha\n", "海洋".encode())


def _canonical(payload: dict[str, object]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


def _unsigned(items: tuple[bytes, ...]) -> dict[str, object]:
    return {
        "schema": PACK_SCHEMA,
        "items": [base64.b64encode(item).decode("ascii") for item in items],
    }


def _rewire(delta: ContextPackDelta, **changes: object) -> ContextPackDelta:
    payload = json.loads(delta.to_bytes())
    payload.update(changes)
    return ContextPackDelta.from_bytes(_canonical(payload))


def test_pack_wire_matches_an_independent_canonical_oracle() -> None:
    pack = ContextPack.build(ITEMS)
    unsigned = _unsigned(ITEMS)
    expected_digest = "sha256:" + hashlib.sha256(_canonical(unsigned)).hexdigest()

    payload = json.loads(pack.to_bytes())

    assert payload == {**unsigned, "digest": expected_digest, "byte_count": len(pack.to_bytes())}
    assert pack.to_bytes() == _canonical(payload)
    assert pack.digest == expected_digest
    assert pack.byte_count == len(pack.to_bytes())


def test_pack_round_trips_through_its_wire_form() -> None:
    pack = ContextPack.build(ITEMS)

    restored = ContextPack.from_bytes(pack.to_bytes())

    assert restored == pack
    assert restored.items == ITEMS
    assert restored.digest == pack.digest
    assert restored.byte_count == pack.byte_count


def test_pack_decoder_rejects_a_missing_or_an_extra_field() -> None:
    payload = json.loads(ContextPack.build(ITEMS).to_bytes())

    for field in payload:
        incomplete = {key: value for key, value in payload.items() if key != field}
        with pytest.raises(ContextPackError):
            ContextPack.from_bytes(_canonical(incomplete))
    with pytest.raises(ContextPackError):
        ContextPack.from_bytes(_canonical({**payload, "unexpected": "value"}))


def test_pack_decoder_rejects_a_digest_that_does_not_match_the_body() -> None:
    payload = json.loads(ContextPack.build(ITEMS).to_bytes())
    payload["digest"] = "sha256:" + "0" * 64

    with pytest.raises(ContextPackError):
        ContextPack.from_bytes(_canonical(payload))


def test_pack_decoder_rejects_a_byte_count_that_does_not_match_the_body() -> None:
    payload = json.loads(ContextPack.build(ITEMS).to_bytes())
    payload["byte_count"] = int(payload["byte_count"]) + 1

    with pytest.raises(ContextPackError):
        ContextPack.from_bytes(_canonical(payload))


@pytest.mark.parametrize(
    "encoded",
    [
        "not base64!!",
        "YWxwaGE",
        "YWxwaGE===",
        "YR==",
        "YWxwaGE\r\n",
    ],
)
def test_pack_decoder_rejects_chunks_that_are_not_standard_base64(encoded: str) -> None:
    payload = json.loads(ContextPack.build((b"alpha",)).to_bytes())
    payload["items"] = [encoded]

    with pytest.raises(ContextPackError):
        ContextPack.from_bytes(_canonical(payload))


def test_pack_decoder_rejects_a_body_that_is_not_a_json_object() -> None:
    for payload in (b"[]", b'"alpha"', b"not json", b"\xff\xfe"):
        with pytest.raises(ContextPackError):
            ContextPack.from_bytes(payload)


def test_from_content_chunks_stay_bounded_valid_and_deterministic() -> None:
    content = "alpha 海洋 beta\nsecond line\nthird\n"

    pack = ContextPack.from_content(content, chunk_bytes=7)

    assert b"".join(pack.items).decode("utf-8") == content
    assert all(len(item) <= 7 for item in pack.items)
    assert all(item.decode("utf-8") for item in pack.items)
    assert pack == ContextPack.from_content(content, chunk_bytes=7)


def test_from_content_keeps_multibyte_characters_whole() -> None:
    content = "海洋" * 40

    pack = ContextPack.from_content(content, chunk_bytes=7)

    assert b"".join(pack.items).decode("utf-8") == content
    assert all(len(item) <= 7 for item in pack.items)
    assert all(item.decode("utf-8") for item in pack.items)


def test_from_content_rejects_a_character_wider_than_the_limit() -> None:
    with pytest.raises(ContextPackError):
        ContextPack.from_content("海", chunk_bytes=2)


@pytest.mark.parametrize("chunk_bytes", [0, -1, True, 1.5, "512"])
def test_from_content_rejects_an_unusable_chunk_limit(chunk_bytes: object) -> None:
    with pytest.raises(ContextPackError):
        ContextPack.from_content("alpha", chunk_bytes=chunk_bytes)


def test_empty_content_produces_an_empty_pack() -> None:
    empty = ContextPack.from_content("")
    none_pack = ContextPack.from_content(None)

    assert empty.items == ()
    assert none_pack.items == ()
    assert empty == ContextPack.build(())
    assert ContextPack.from_bytes(empty.to_bytes()) == empty
    assert empty.byte_count == len(empty.to_bytes())


def test_delta_wire_carries_exactly_the_contract_fields() -> None:
    base = ContextPack.build((b"alpha",))
    target = ContextPack.build((b"alpha", b"beta"))
    delta = ContextPackDelta.between(base, target)

    payload = json.loads(delta.to_bytes())

    assert set(payload) == {"schema", "base_digest", "target_digest", "prefix_items", "appended"}
    assert payload["schema"] == DELTA_SCHEMA
    assert payload["base_digest"] == base.digest
    assert payload["target_digest"] == target.digest
    assert payload["prefix_items"] == 1
    assert payload["appended"] == [base64.b64encode(b"beta").decode("ascii")]
    assert delta.byte_count == len(delta.to_bytes())


def test_delta_decoder_rejects_a_missing_or_an_extra_field() -> None:
    payload = json.loads(
        ContextPackDelta.between(ContextPack.build((b"a",)), ContextPack.build((b"a", b"b"))).to_bytes()
    )

    for field in payload:
        incomplete = {key: value for key, value in payload.items() if key != field}
        with pytest.raises(ContextPackError):
            ContextPackDelta.from_bytes(_canonical(incomplete))
    with pytest.raises(ContextPackError):
        ContextPackDelta.from_bytes(_canonical({**payload, "byte_count": 10}))


@pytest.mark.parametrize("prefix", [True, False, 1.5, -1, "1", None, [1]])
def test_delta_decoder_rejects_a_prefix_that_is_not_a_non_negative_integer(prefix: object) -> None:
    delta = ContextPackDelta.between(ContextPack.build((b"a",)), ContextPack.build((b"a", b"b")))

    with pytest.raises(ContextPackError):
        _rewire(delta, prefix_items=prefix)


@pytest.mark.parametrize(
    "changes",
    [
        {"base_digest": "not-a-digest"},
        {"target_digest": "not-a-digest"},
        {"base_digest": "sha256:tooshort"},
        {"appended": ["not base64!!"]},
        {"appended": "beta"},
    ],
)
def test_delta_decoder_rejects_a_payload_outside_the_contract(changes: dict[str, object]) -> None:
    delta = ContextPackDelta.between(ContextPack.build((b"a",)), ContextPack.build((b"a", b"b")))

    with pytest.raises(ContextPackError):
        _rewire(delta, **changes)


@pytest.mark.parametrize("prefix", [0, 1, 2, 3])
def test_a_receiver_rebuilds_the_target_from_serialized_bytes_for_any_prefix(prefix: int) -> None:
    base = ContextPack.build((b"a", b"b", b"c"))
    target = ContextPack.build((b"a", b"b", b"c", b"d"))
    delta = ContextPackDelta.between(base, target)
    rewritten = _rewire(
        delta,
        prefix_items=prefix,
        appended=[base64.b64encode(item).decode("ascii") for item in target.items[prefix:]],
    )

    rebuilt = apply_context_pack_delta(
        ContextPack.from_bytes(base.to_bytes()), ContextPackDelta.from_bytes(rewritten.to_bytes())
    )

    assert rebuilt.to_bytes() == target.to_bytes()
    assert b"".join(rebuilt.items) == b"".join(target.items)


@pytest.mark.parametrize(
    "target_items",
    [(b"new", b"b", b"old"), (b"a", b"new", b"old"), (b"a", b"b", b"new"), (b"a", b"b", b"old", b"tail"), ()],
)
def test_a_receiver_rebuilds_a_change_at_any_position(target_items: tuple[bytes, ...]) -> None:
    base = ContextPack.build((b"a", b"b", b"old"))
    target = ContextPack.build(target_items)
    delta = ContextPackDelta.between(base, target)

    rebuilt = apply_context_pack_delta(
        ContextPack.from_bytes(base.to_bytes()),
        ContextPackDelta.from_bytes(delta.to_bytes()),
    )

    assert rebuilt.to_bytes() == target.to_bytes()


def test_a_delta_rejects_a_base_it_was_not_built_for() -> None:
    base = ContextPack.build((b"one",))
    delta = ContextPackDelta.between(base, ContextPack.build((b"one", b"two")))

    with pytest.raises(ContextPackError):
        apply_context_pack_delta(ContextPack.build((b"other",)), delta)


def test_a_delta_rejects_a_prefix_beyond_its_base() -> None:
    base = ContextPack.build(())
    delta = ContextPackDelta(base.digest, "sha256:" + "0" * 64, 1, ())

    with pytest.raises(ContextPackError):
        apply_context_pack_delta(base, delta)


def test_a_delta_rejects_a_target_digest_that_does_not_match_its_body() -> None:
    base = ContextPack.build((b"a",))
    delta = ContextPackDelta(base.digest, "sha256:" + "0" * 64, 0, (b"b",))

    with pytest.raises(ContextPackError):
        apply_context_pack_delta(base, delta)


def test_a_delta_keeps_the_body_intact_when_nothing_changed() -> None:
    pack = ContextPack.build((b"alpha", b"beta"))

    delta = ContextPackDelta.between(pack, pack)

    assert delta.prefix_items == len(pack.items)
    assert delta.appended == ()
    assert apply_context_pack_delta(pack, delta).to_bytes() == pack.to_bytes()


def test_build_rejects_chunks_that_are_not_bytes() -> None:
    with pytest.raises(ContextPackError):
        ContextPack.build(("alpha",))
    with pytest.raises(ContextPackError):
        ContextPack.build(b"alpha")
