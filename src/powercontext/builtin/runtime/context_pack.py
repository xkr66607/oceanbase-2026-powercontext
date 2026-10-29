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

"""Context Pack: a wire contract for replaying prepared context incrementally.

A :class:`ContextPack` carries one prepared context body as an ordered tuple of
byte chunks. The wire form is a canonical JSON object with exactly four fields
(``schema``, ``items``, ``digest``, ``byte_count``) so that any receiver can
validate what it received without trusting the sender.

A :class:`ContextPackDelta` carries the difference between two packs: how many
leading chunks of the base pack the receiver may keep, plus the target's
remaining chunks. A receiver that holds the serialized base pack and the
serialized delta therefore rebuilds the target body from wire bytes alone, with
no shared process state and no reference to the sender's objects.

The digest binds a pack to its chunk list. It is computed over the canonical
JSON of ``schema`` plus ``items`` only, so the ``byte_count`` field can report
the exact length of the serialized form — including itself — without the digest
depending on the length it reports.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Final

__all__ = [
    "DEFAULT_CHUNK_BYTES",
    "DELTA_SCHEMA",
    "INCREMENTAL_CHUNK_BYTES",
    "PACK_SCHEMA",
    "ContextPack",
    "ContextPackDelta",
    "ContextPackError",
    "apply_context_pack_delta",
]

PACK_SCHEMA: Final = "powercontext.context-pack.v1"
DELTA_SCHEMA: Final = "powercontext.context-pack-delta.v1"
DEFAULT_CHUNK_BYTES: Final = 512

#: Chunk limit used when the Runtime packs one prepared context for transfer.
#:
#: The limit is a trade-off. Small chunks let a receiver keep more of the
#: previous pack when a body changes late, but every chunk costs a little extra
#: wire overhead. 512 bytes keeps a prepared body split into enough chunks to
#: reuse its stable prefix, while staying small enough that the per-chunk
#: overhead stays negligible next to the body it carries.
INCREMENTAL_CHUNK_BYTES: Final = DEFAULT_CHUNK_BYTES

_PACK_FIELDS: Final = frozenset({"schema", "items", "digest", "byte_count"})
_DELTA_FIELDS: Final = frozenset({"schema", "base_digest", "target_digest", "prefix_items", "appended"})
_DIGEST_PATTERN: Final = re.compile(r"\Asha256:[0-9a-f]{64}\Z")
_BYTE_COUNT_MAX_STEPS: Final = 8


class ContextPackError(Exception):
    """Report a Context Pack or delta that violates the wire contract."""


@dataclass(frozen=True)
class ContextPack:
    """One prepared context body, split into ordered byte chunks.

    ``items`` is the only state. ``digest`` and ``byte_count`` are derived, so a
    pack can never claim a checksum or a length that its own content does not
    support.
    """

    items: tuple[bytes, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.items, tuple):
            object.__setattr__(self, "items", tuple(self.items))
        for item in self.items:
            if not isinstance(item, bytes):
                raise ContextPackError("pack-item-type-invalid")

    @classmethod
    def build(cls, items: Iterable[bytes]) -> ContextPack:
        """Build a pack from an ordered sequence of byte chunks."""

        if isinstance(items, (bytes, bytearray, str)):
            raise ContextPackError("pack-items-type-invalid")
        try:
            normalized = tuple(items)
        except TypeError as error:
            raise ContextPackError("pack-items-type-invalid") from error
        return cls(items=normalized)

    @classmethod
    def from_content(cls, content: str | None, *, chunk_bytes: int = DEFAULT_CHUNK_BYTES) -> ContextPack:
        """Split one context body into deterministic, bounded, valid UTF-8 chunks.

        Chunks never split a UTF-8 character and never exceed ``chunk_bytes``.
        Whole lines are packed together while they fit, and a line that is
        longer than the limit is split at fixed capacity. The split depends
        only on the content and the limit, so the same body always yields the
        same chunks — which is what lets a later body reuse the leading chunks
        of an earlier one.
        """
        if content is None:
            return cls(items=())
        if not isinstance(content, str):
            raise ContextPackError("pack-content-type-invalid")
        if isinstance(chunk_bytes, bool) or not isinstance(chunk_bytes, int) or chunk_bytes <= 0:
            raise ContextPackError("pack-chunk-bytes-invalid")
        return cls(items=_chunk_content(content, chunk_bytes))

    @property
    def digest(self) -> str:
        """Report the ``sha256:<hex>`` digest of this pack's schema and chunks."""

        return _pack_digest(self.items)

    @property
    def byte_count(self) -> int:
        """Report the exact serialized length of this pack, including the field itself."""

        return len(self.to_bytes())

    def to_bytes(self) -> bytes:
        """Serialize this pack into its canonical wire form."""

        return _canonical_json(self._wire_payload())

    def _wire_payload(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "schema": PACK_SCHEMA,
            "items": [_encode_item(item) for item in self.items],
            "digest": self.digest,
        }
        # `byte_count` reports the length of the serialization that contains it,
        # so the value has to settle on a fixed point before it can be written.
        count = 0
        for _ in range(_BYTE_COUNT_MAX_STEPS):
            candidate = {**payload, "byte_count": count}
            length = len(_canonical_json(candidate))
            if length == count:
                return candidate
            count = length
        raise ContextPackError("pack-byte-count-not-convergent")

    @classmethod
    def from_bytes(cls, payload: bytes) -> ContextPack:
        """Validate and decode one serialized pack."""

        decoded = _decode_json_object(payload)
        if set(decoded) != _PACK_FIELDS:
            raise ContextPackError("pack-fields-invalid")
        if decoded["schema"] != PACK_SCHEMA:
            raise ContextPackError("pack-schema-invalid")
        items_value = decoded["items"]
        if not isinstance(items_value, list):
            raise ContextPackError("pack-items-invalid")
        items = tuple(_decode_item(value) for value in items_value)
        digest = decoded["digest"]
        if not isinstance(digest, str) or digest != _pack_digest(items):
            raise ContextPackError("pack-digest-invalid")
        byte_count = decoded["byte_count"]
        if isinstance(byte_count, bool) or not isinstance(byte_count, int):
            raise ContextPackError("pack-byte-count-invalid")
        if byte_count != len(_canonical_json(decoded)):
            raise ContextPackError("pack-byte-count-mismatch")
        return cls(items=items)


@dataclass(frozen=True)
class ContextPackDelta:
    """The difference between a base pack and a target pack.

    ``prefix_items`` counts the leading chunks of the base pack the receiver
    keeps; ``appended`` carries the target's remaining chunks. Together they
    rebuild the target body without resending the shared prefix.
    """

    base_digest: str
    target_digest: str
    prefix_items: int
    appended: tuple[bytes, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.appended, tuple):
            object.__setattr__(self, "appended", tuple(self.appended))
        for item in self.appended:
            if not isinstance(item, bytes):
                raise ContextPackError("delta-appended-item-invalid")
        if not _is_digest(self.base_digest):
            raise ContextPackError("delta-base-digest-invalid")
        if not _is_digest(self.target_digest):
            raise ContextPackError("delta-target-digest-invalid")
        if isinstance(self.prefix_items, bool) or not isinstance(self.prefix_items, int) or self.prefix_items < 0:
            raise ContextPackError("delta-prefix-invalid")

    @classmethod
    def between(cls, base: ContextPack, target: ContextPack) -> ContextPackDelta:
        """Describe how to turn ``base`` into ``target``.

        The longest shared chunk prefix is kept, so the delta carries only the
        target's remaining chunks.
        """

        if not isinstance(base, ContextPack) or not isinstance(target, ContextPack):
            raise ContextPackError("delta-pack-type-invalid")
        prefix = 0
        for base_item, target_item in zip(base.items, target.items, strict=False):
            if base_item != target_item:
                break
            prefix += 1
        return cls(
            base_digest=base.digest,
            target_digest=target.digest,
            prefix_items=prefix,
            appended=target.items[prefix:],
        )

    @property
    def byte_count(self) -> int:
        """Report the exact serialized length of this delta."""

        return len(self.to_bytes())

    def to_bytes(self) -> bytes:
        """Serialize this delta into its canonical wire form."""

        return _canonical_json({
            "schema": DELTA_SCHEMA,
            "base_digest": self.base_digest,
            "target_digest": self.target_digest,
            "prefix_items": self.prefix_items,
            "appended": [_encode_item(item) for item in self.appended],
        })

    @classmethod
    def from_bytes(cls, payload: bytes) -> ContextPackDelta:
        """Validate and decode one serialized delta."""

        decoded = _decode_json_object(payload)
        if set(decoded) != _DELTA_FIELDS:
            raise ContextPackError("delta-fields-invalid")
        if decoded["schema"] != DELTA_SCHEMA:
            raise ContextPackError("delta-schema-invalid")
        appended_value = decoded["appended"]
        if not isinstance(appended_value, list):
            raise ContextPackError("delta-appended-invalid")
        appended = tuple(_decode_item(value) for value in appended_value)
        prefix = decoded["prefix_items"]
        if isinstance(prefix, bool) or not isinstance(prefix, int) or prefix < 0:
            raise ContextPackError("delta-prefix-invalid")
        base_digest = decoded["base_digest"]
        target_digest = decoded["target_digest"]
        if not isinstance(base_digest, str) or not _is_digest(base_digest):
            raise ContextPackError("delta-base-digest-invalid")
        if not isinstance(target_digest, str) or not _is_digest(target_digest):
            raise ContextPackError("delta-target-digest-invalid")
        return cls(
            base_digest=base_digest,
            target_digest=target_digest,
            prefix_items=prefix,
            appended=appended,
        )


def apply_context_pack_delta(base: ContextPack, delta: ContextPackDelta) -> ContextPack:
    """Rebuild the target pack from a base pack and a delta.

    The base and the delta are validated independently of how they were
    produced: the delta must name the base it was built for, must not claim
    more prefix chunks than the base holds, and must reproduce the target
    digest it announces.
    """

    if not isinstance(base, ContextPack):
        raise ContextPackError("delta-base-type-invalid")
    if not isinstance(delta, ContextPackDelta):
        raise ContextPackError("delta-type-invalid")
    if delta.base_digest != base.digest:
        raise ContextPackError("delta-base-digest-mismatch")
    if delta.prefix_items > len(base.items):
        raise ContextPackError("delta-prefix-out-of-range")
    target = ContextPack.build(base.items[: delta.prefix_items] + delta.appended)
    if target.digest != delta.target_digest:
        raise ContextPackError("delta-target-digest-mismatch")
    return target


def _canonical_json(payload: Mapping[str, object]) -> bytes:
    """Serialize one wire object as UTF-8 JSON with sorted keys and no padding."""

    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _pack_digest(items: tuple[bytes, ...]) -> str:
    """Digest the pack's schema and chunk list, and nothing else."""

    unsigned = {"schema": PACK_SCHEMA, "items": [_encode_item(item) for item in items]}
    return "sha256:" + hashlib.sha256(_canonical_json(unsigned)).hexdigest()


def _encode_item(item: bytes) -> str:
    """Encode one chunk as standard Base64."""

    return base64.b64encode(item).decode("ascii")


def _decode_item(value: object) -> bytes:
    """Decode one standard Base64 chunk, rejecting anything non-canonical."""

    if not isinstance(value, str):
        raise ContextPackError("pack-item-type-invalid")
    try:
        decoded = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as error:
        raise ContextPackError("pack-item-base64-invalid") from error
    if _encode_item(decoded) != value:
        raise ContextPackError("pack-item-base64-non-canonical")
    return decoded


def _decode_json_object(payload: bytes) -> dict[str, object]:
    """Decode one wire payload into a JSON object."""

    if not isinstance(payload, (bytes, bytearray)):
        raise ContextPackError("pack-payload-type-invalid")
    try:
        decoded = json.loads(bytes(payload).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ContextPackError("pack-payload-not-json") from error
    if not isinstance(decoded, dict):
        raise ContextPackError("pack-payload-not-object")
    return decoded


def _is_digest(value: object) -> bool:
    """Report whether one value is a well-formed pack digest."""

    return isinstance(value, str) and _DIGEST_PATTERN.match(value) is not None


def _chunk_content(content: str, chunk_bytes: int) -> tuple[bytes, ...]:
    """Split one encoded body into bounded chunks that keep characters intact.

    Lines are packed together while they fit, so a body that grows by whole
    lines keeps its earlier chunks intact. A line longer than the limit is
    split at fixed capacity instead, and it always starts a fresh chunk so that
    the lines before it stay a stable prefix of their own.
    """

    chunks: list[bytes] = []
    pending = bytearray()
    for line in content.splitlines(keepends=True):
        encoded = line.encode("utf-8")
        if len(encoded) > chunk_bytes:
            if pending:
                chunks.append(bytes(pending))
                pending = bytearray()
            chunks.extend(_split_utf8(encoded, chunk_bytes))
            continue
        if len(pending) + len(encoded) > chunk_bytes:
            chunks.append(bytes(pending))
            pending = bytearray()
        pending.extend(encoded)
    if pending:
        chunks.append(bytes(pending))
    return tuple(chunks)


def _split_utf8(data: bytes, chunk_bytes: int) -> list[bytes]:
    """Split encoded bytes at fixed capacity without cutting a character."""

    pieces: list[bytes] = []
    start = 0
    total = len(data)
    while start < total:
        end = min(start + chunk_bytes, total)
        # A UTF-8 character may straddle the limit, so back off to the last
        # boundary that does not split one.
        while end > start and end < total and (data[end] & 0xC0) == 0x80:
            end -= 1
        if end == start:
            raise ContextPackError("pack-chunk-bytes-too-small")
        pieces.append(data[start:end])
        start = end
    return pieces
