"""Reference implementation of the decision rules documented in gaode/SKILL.md.

This module is part of the *mock* verification harness only:

- it never talks to Amap and never contains POI data;
- it implements the documented parsing, hard constraints, dedupe, city check and
  stable ordering so the rules can be executed and tested;
- a passing test here proves the documented rules are self-consistent and that the
  mock server follows the published contract.  It does NOT prove how a host model
  will follow the prose, and it is not a real Amap integration test.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

NUMBER_RE = re.compile(r"^-?\d+(?:\.\d+)?$")
COORD_SPLIT_RE = re.compile(r"^[^,]+,[^,]+$")

RATE_LIMIT_INFO = frozenset({
    "ACCESS_TOO_FREQUENT", "CUQPS_HAS_EXCEEDED_THE_LIMIT",
    "ABROAD_DAILY_QUERY_OVER_LIMIT",
})
DETERMINISTIC_INFO = frozenset({
    "INVALID_USER_KEY", "DAILY_QUERY_OVER_LIMIT", "SERVICE_NOT_AVAILABLE",
    "INSUFFICIENT_ABROAD_PRIVILEGES", "OUT_OF_SERVICE", "ILLEGAL_CONTENT",
    "INVALID_PARAMS",
})
TRANSIENT_INFO = frozenset({"UNKNOWN_ERROR"})
TRANSIENT_WORDS = (
    "timeout", "timed out", "etimedout", "econnreset", "econnrefused",
    "socket", "network", "internal error", "internal_error", "超时", "网络",
)

MAX_RESULTS = 3
DEDUPE_RADIUS_M = 50.0
ECHO_TOLERANCE_DEG = 0.001

# Default ordering when the user gives no preference (SKILL.md 6.2):
# walking time -> type accuracy -> rating -> per-capita cost.
DEFAULT_PREFS = ("distance", "type", "rating", "cost")

# Small, explicitly heuristic synonym table.  It is not an official Amap
# taxonomy: it only keeps the documented H6 type constraint from killing
# legitimate matches such as "星巴克咖啡" for a "咖啡馆" query.
TYPE_SYNONYMS = {
    "咖啡": ("咖啡", "咖啡厅", "咖啡馆", "coffee"),
    "餐厅": ("餐厅", "饭店", "小吃", "快餐", "火锅", "烧烤", "料理", "面馆", "食堂"),
    "吃饭": ("餐厅", "饭店", "小吃", "快餐", "火锅", "烧烤", "料理", "面馆", "食堂"),
    "美食": ("餐厅", "饭店", "小吃", "快餐", "火锅", "烧烤", "料理", "面馆", "食堂"),
    "公园": ("公园", "绿地", "景区"),
    "便利店": ("便利店", "超市", "小卖部"),
    "药店": ("药店", "药房", "医药"),
    "酒店": ("酒店", "宾馆", "旅馆", "民宿"),
    "银行": ("银行", "atm", "信用社"),
    "加油站": ("加油站", "充电站", "加气站"),
    "地铁": ("地铁", "轨道交通", "轻轨"),
    "商场": ("商场", "购物中心", "百货"),
    "医院": ("医院", "诊所", "卫生服务"),
    "书店": ("书店", "书城", "图书"),
}

# Positive-only typecode hints (project heuristic, not an official enum).
TYPECODE_HINTS = {
    "咖啡": ("0505",),
    "餐厅": ("0501", "0502", "0503", "0504", "0506", "0507", "0508", "0509"),
    "公园": ("1101",),
}


class CoordError(ValueError):
    """Coordinate cannot be used as-is."""


class ToolFailure(Exception):
    """A tool call failed; `kind` drives the retry decision."""

    def __init__(self, tool: str, message: str, kind: str) -> None:
        super().__init__(f"{tool}: {message}")
        self.tool = tool
        self.message = message
        self.kind = kind


class DataError(ValueError):
    """A tool call succeeded but its payload cannot support a recommendation."""


@dataclass(frozen=True)
class Coord:
    lng: float
    lat: float

    def as_param(self) -> str:
        return f"{self.lng:.6f},{self.lat:.6f}"


@dataclass(frozen=True)
class Origin:
    coord: Coord
    source: str  # "input" | "maps_geo"
    address: str = ""
    level: str = ""


@dataclass
class PoiStub:
    id: str
    name: str
    address: str = ""
    typecode: str = ""


@dataclass
class Poi:
    id: str
    name: str
    coord: Coord
    address: str = ""
    type: str = ""
    typecode: str = ""  # comes from the search stub; detail has no typecode
    city: str = ""
    rating: float | None = None
    cost: float | None = None
    open_time: str | None = None
    city_state: str = "unknown"  # match | mismatch | unknown


@dataclass
class Route:
    distance_m: float
    duration_s: float
    origin_echo: Coord | None = None
    destination_echo: Coord | None = None


@dataclass
class Candidate:
    poi: Poi
    distance_m: float
    duration_s: float


@dataclass
class Result:
    items: list[Candidate] = field(default_factory=list)
    origin: Origin | None = None
    notes: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)


# ---------------------------------------------------------------------------
# coordinates
# ---------------------------------------------------------------------------


def parse_coord(raw: Any) -> Coord:
    """Parse the canonical `lng,lat` string.  Never swaps, never repairs."""
    if not isinstance(raw, str):
        raise CoordError(f"coordinate must be a string, got {type(raw).__name__}")
    text = raw.strip()
    if not COORD_SPLIT_RE.fullmatch(text):
        raise CoordError(f"expected exactly one comma: {raw!r}")
    left, right = (part.strip() for part in text.split(","))
    if not left or not right:
        raise CoordError(f"empty component: {raw!r}")
    lng, lat = parse_number(left), parse_number(right)
    if lng is None or lat is None:
        raise CoordError(f"non-numeric component: {raw!r}")
    if not (-180.0 <= lng <= 180.0):
        raise CoordError(f"longitude out of range: {lng}")
    if not (-90.0 <= lat <= 90.0):
        raise CoordError(f"latitude out of range: {lat}")
    return Coord(lng, lat)


def coords_close(a: Coord, b: Coord, tolerance: float = ECHO_TOLERANCE_DEG) -> bool:
    return abs(a.lng - b.lng) <= tolerance and abs(a.lat - b.lat) <= tolerance


def haversine_m(a: Coord, b: Coord) -> float:
    radius = 6371008.8
    p1, p2 = math.radians(a.lat), math.radians(b.lat)
    dp, dl = p2 - p1, math.radians(b.lng - a.lng)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(h))


def format_distance(meters: float) -> str:
    if meters >= 1000:
        return f"{meters / 1000:.1f} 公里"
    return f"{round(meters)} 米"


def format_minutes(seconds: float) -> str:
    if seconds < 60:
        return "不足 1 分钟"
    return f"{round(seconds / 60)} 分钟"


# ---------------------------------------------------------------------------
# scalars, names, cities
# ---------------------------------------------------------------------------


def parse_number(value: Any) -> float | None:
    """Accept numbers or pure numeric strings; everything else is invalid."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    if isinstance(value, str):
        text = value.strip()
        if NUMBER_RE.fullmatch(text):
            return float(text)
    return None


def _text(value: Any) -> str:
    """Normalise `[]` / None / whitespace away; keep real strings only."""
    if isinstance(value, str):
        text = value.strip()
        return "" if text in {"", "-"} else text
    return ""


def normalize_name(value: str) -> str:
    text = unicodedata.normalize("NFKC", value or "").lower()
    return re.sub(r"[\s\-·•()（）\[\]【】,，.。]", "", text)


def keyword_type_tokens(keywords: str) -> tuple[str, ...]:
    """Return synonym tokens for a known place type; empty means "cannot judge".

    Keeping the fallback empty is deliberate: an unknown phrase such as
    "适合自习的地方" must not reject every POI by literal substring matching.
    """
    text = normalize_name(keywords)
    if not text:
        return ()
    tokens: list[str] = []
    for key, synonyms in TYPE_SYNONYMS.items():
        if key in text or any(synonym in text for synonym in synonyms):
            for token in synonyms:
                if token not in tokens:
                    tokens.append(token)
    return tuple(tokens)


def _type_rank_tokens(poi: Poi, keywords: str, tokens: Sequence[str]) -> int | None:
    text = normalize_name(keywords)
    name = normalize_name(poi.name)
    poi_type = normalize_name(poi.type)
    if text and text in name:
        return 0
    if any(token in name for token in tokens):
        return 1
    if (text and text in poi_type) or any(token in poi_type for token in tokens):
        return 2
    for key, prefixes in TYPECODE_HINTS.items():
        if key in text and poi.typecode and poi.typecode.startswith(tuple(prefixes)):
            return 3
    return None


def type_rank(poi: Poi, keywords: str) -> int:
    """0..3 = increasingly loose match, 5 = unknown keyword, 6 = mismatch."""
    tokens = keyword_type_tokens(keywords)
    if not tokens:
        return 5
    rank = _type_rank_tokens(poi, keywords, tokens)
    return 6 if rank is None else rank


def is_type_relevant(poi: Poi, keywords: str) -> bool:
    """H6: obvious type mismatches are excluded; unknown keywords are not judged."""
    tokens = keyword_type_tokens(keywords)
    if not tokens:
        return True
    return _type_rank_tokens(poi, keywords, tokens) is not None


_CITY_SUFFIXES = ("特别行政区", "自治区", "自治州", "地区", "市", "省", "盟")


def normalize_city(value: Any) -> str:
    text = unicodedata.normalize("NFKC", _text(value)).replace(" ", "")
    if not text:
        return ""
    for suffix in _CITY_SUFFIXES:
        if text.endswith(suffix) and len(text) > len(suffix):
            text = text[: -len(suffix)]
            break
    return text


def cities_match(requested: Any, candidate: Any) -> bool | None:
    """True/False when both sides are usable, None when the answer is unknown."""
    left, right = normalize_city(requested), normalize_city(candidate)
    if not left or not right:
        return None
    if left == right:
        return True
    if min(len(left), len(right)) >= 2 and (left in right or right in left):
        return True
    return False


def city_state(poi: Poi, requested_city: str) -> str:
    """Use detail `city` (cityname) then the address prefix.

    `maps_search_detail` does not return `province`, so it must not be consulted.
    """
    matched = cities_match(requested_city, poi.city)
    if matched is True:
        return "match"
    if matched is False:
        return "mismatch"
    if normalize_city(requested_city) and normalize_city(requested_city) in normalize_city(poi.address):
        return "match"
    return "unknown"


# ---------------------------------------------------------------------------
# envelopes and payloads
# ---------------------------------------------------------------------------


def classify_error(message: str) -> str:
    """Classify by Amap `info` text; the MCP layer never exposes numeric infocodes.

    Info names are matched as whole upper-case tokens and 5xx as standalone
    numbers, so a message like "POI 5001 not found" is not mistaken for a 5xx.
    """
    text = message or ""
    upper = text.upper()
    info_tokens = set(re.findall(r"[A-Z][A-Z0-9_]+", upper))
    if info_tokens & RATE_LIMIT_INFO:
        return "rate_limited"
    if "访问过于频繁" in text or "限流" in text:
        return "rate_limited"
    if info_tokens & DETERMINISTIC_INFO:
        return "deterministic"
    if info_tokens & TRANSIENT_INFO or "未知错误" in text:
        return "transient"
    if re.search(r"\b(?:500|502|503|504)\b", text):
        return "transient"
    lowered = text.lower()
    if any(word in lowered for word in TRANSIENT_WORDS):
        return "transient"
    return "deterministic"  # conservative default: do not hammer the service


def parse_envelope(tool: str, response: Any) -> Mapping[str, Any]:
    """Return the decoded JSON body or raise ToolFailure."""
    if not isinstance(response, Mapping):
        raise ToolFailure(tool, f"malformed MCP response: {type(response).__name__}", "malformed")
    if "error" in response and response.get("error"):
        error = response["error"]
        message = error.get("message", "") if isinstance(error, Mapping) else str(error)
        raise ToolFailure(tool, message, classify_error(message))

    content = response.get("content")
    if not isinstance(content, list) or not content:
        raise ToolFailure(tool, "missing content", "malformed")
    first = content[0]
    text = first.get("text", "") if isinstance(first, Mapping) else ""
    if response.get("isError") is True:
        raise ToolFailure(tool, text, classify_error(text))
    if not isinstance(text, str):
        raise ToolFailure(tool, "content text is not a string", "malformed")
    try:
        body = json.loads(text)
    except json.JSONDecodeError as error:
        raise ToolFailure(tool, f"content is not JSON: {error}", "malformed") from error
    if not isinstance(body, Mapping):
        raise ToolFailure(tool, "JSON body is not an object", "malformed")
    return body


def parse_geo(body: Mapping[str, Any]) -> list[dict[str, Any]]:
    hits = body.get("return")
    if not isinstance(hits, list):
        raise DataError("maps_geo payload has no `return` array")
    return [hit for hit in hits if isinstance(hit, Mapping)]


def parse_search(body: Mapping[str, Any]) -> list[PoiStub]:
    pois = body.get("pois")
    if pois is None:
        return []
    if not isinstance(pois, list):
        raise DataError("search payload `pois` is not an array")
    stubs: list[PoiStub] = []
    for poi in pois:
        if not isinstance(poi, Mapping):
            continue
        poi_id = _text(poi.get("id"))
        if not poi_id:
            continue
        stubs.append(
            PoiStub(
                id=poi_id,
                name=_text(poi.get("name")),
                address=_text(poi.get("address")),
                typecode=_text(poi.get("typecode")),
            )
        )
    return stubs


def _biz_value(body: Mapping[str, Any], key: str) -> Any:
    nested = body.get("biz_ext")
    if isinstance(nested, Mapping) and key in nested and nested.get(key) not in (None, "", []):
        return nested[key]
    return body.get(key)


def parse_detail(body: Mapping[str, Any], requested_id: str = "",
                 fallback_typecode: str = "") -> Poi:
    poi_id = _text(body.get("id"))
    if not poi_id:
        raise DataError("detail payload has no POI id")
    if requested_id and poi_id != requested_id:
        raise DataError(f"detail id mismatch: requested {requested_id}, got {poi_id}")
    coord_raw = _text(body.get("location"))
    if not coord_raw:
        raise DataError("detail has no location")
    try:
        coord = parse_coord(coord_raw)
    except CoordError as exc:
        raise DataError(f"detail location invalid: {exc}") from exc

    rating = parse_number(_biz_value(body, "rating"))
    if rating is not None and not (0.0 <= rating <= 5.0):
        rating = None
    cost = parse_number(_biz_value(body, "cost"))
    if cost is not None and cost < 0:
        cost = None
    open_time = _text(_biz_value(body, "open_time")) or None

    # 0.0.8 detail fields: id/name/location/address/business_area/city/type/
    # alias/photos + flattened biz_ext.  There is no `province` and no
    # `typecode`; the latter is carried over from the search stub.
    return Poi(
        id=poi_id,
        name=_text(body.get("name")),
        coord=coord,
        address=_text(body.get("address")),
        type=_text(body.get("type")),
        typecode=_text(body.get("typecode")) or fallback_typecode,
        city=_text(body.get("city")),
        rating=rating,
        cost=cost,
        open_time=open_time,
    )


def parse_route(body: Mapping[str, Any], origin: Coord,
                destination: Coord | None = None) -> Route:
    route = body.get("route")
    if not isinstance(route, Mapping):
        raise DataError("walking payload has no `route`")
    paths = route.get("paths")
    if not isinstance(paths, list) or not paths:
        raise DataError("walking payload has no `paths[]`")

    valid: list[tuple[float, float, int]] = []
    for index, path in enumerate(paths):
        if not isinstance(path, Mapping):
            continue
        distance = parse_number(path.get("distance"))
        duration = parse_number(path.get("duration"))
        if distance is None or distance < 0 or duration is None or duration <= 0:
            continue
        valid.append((duration, distance, index))
    if not valid:
        raise DataError("walking path distance/duration missing or invalid "
                        "(numbers and numeric strings are both accepted)")

    duration, distance, _ = min(valid, key=lambda item: (item[0], item[1], item[2]))

    origin_echo = destination_echo = None
    raw_origin, raw_destination = route.get("origin"), route.get("destination")
    try:
        origin_echo = parse_coord(raw_origin) if raw_origin else None
    except CoordError:
        origin_echo = None
    try:
        destination_echo = parse_coord(raw_destination) if raw_destination else None
    except CoordError:
        destination_echo = None
    if origin_echo is not None and not coords_close(origin_echo, origin):
        raise DataError("walking origin echo does not match the requested origin")
    if (destination is not None and destination_echo is not None
            and not coords_close(destination_echo, destination)):
        raise DataError("walking destination echo does not match the requested POI")
    return Route(distance_m=distance, duration_s=duration, origin_echo=origin_echo,
                 destination_echo=destination_echo)


# ---------------------------------------------------------------------------
# dedupe
# ---------------------------------------------------------------------------


def dedupe_stubs(stubs: Iterable[PoiStub]) -> list[PoiStub]:
    seen_ids: set[str] = set()
    seen_name_address: set[tuple[str, str]] = set()
    kept: list[PoiStub] = []
    for stub in stubs:
        key = (normalize_name(stub.name), stub.address.strip())
        if stub.id in seen_ids or (key[0] and key in seen_name_address):
            continue
        seen_ids.add(stub.id)
        seen_name_address.add(key)
        kept.append(stub)
    return kept


def _poi_richness(poi: Poi) -> tuple[int, ...]:
    """Higher tuple = more optional fields already verified.

    Ordered as documented in SKILL.md 6.5: rating/cost/open_time, then address,
    then typecode; the caller keeps the earlier record when still tied.
    """
    return (
        int(poi.rating is not None),
        int(poi.cost is not None),
        int(poi.open_time is not None),
        int(bool(poi.address)),
        int(bool(poi.typecode)),
    )


def _merge_missing(target: Poi, source: Poi) -> None:
    """Fill gaps only; never overwrite a verified value with a missing one."""
    for name in ("address", "type", "typecode", "city"):
        if not getattr(target, name) and getattr(source, name):
            setattr(target, name, getattr(source, name))
    for name in ("rating", "cost", "open_time"):
        if getattr(target, name) is None and getattr(source, name) is not None:
            setattr(target, name, getattr(source, name))


def same_place(a: Poi, b: Poi) -> bool:
    """Id, or same normalized name within 50 m and no conflicting typecode.

    A differing non-empty `typecode` is treated as different categories and
    therefore different stores even when the names look identical.
    """
    if a.id and b.id and a.id == b.id:
        return True
    name_a, name_b = normalize_name(a.name), normalize_name(b.name)
    if not name_a or name_a != name_b:
        return False
    if haversine_m(a.coord, b.coord) > DEDUPE_RADIUS_M:
        return False
    if a.typecode and b.typecode and a.typecode != b.typecode:
        return False
    # Without a typecode, a clearly different address is the only remaining
    # signal that these are two shops rather than one duplicated record.
    if not a.typecode and not b.typecode:
        address_a, address_b = normalize_name(a.address), normalize_name(b.address)
        if (address_a and address_b and address_a != address_b
                and address_a not in address_b and address_b not in address_a):
            return False
    return True


def dedupe_pois(pois: Sequence[Poi]) -> list[Poi]:
    kept: list[Poi] = []
    for poi in pois:
        for index, other in enumerate(kept):
            if same_place(poi, other):
                if _poi_richness(poi) > _poi_richness(other):
                    _merge_missing(poi, other)
                    kept[index] = poi
                else:
                    _merge_missing(other, poi)
                break
        else:
            kept.append(poi)
    return kept


def dedupe_candidates(candidates: Sequence[Candidate]) -> list[Candidate]:
    """Global dedupe across radius expansions (not just `seen` ids)."""
    kept: list[Candidate] = []
    for candidate in candidates:
        for index, other in enumerate(kept):
            if same_place(candidate.poi, other.poi):
                if _poi_richness(candidate.poi) > _poi_richness(other.poi):
                    _merge_missing(candidate.poi, other.poi)
                    kept[index] = candidate
                else:
                    _merge_missing(other.poi, candidate.poi)
                break
        else:
            kept.append(candidate)
    return kept


# ---------------------------------------------------------------------------
# ordering
# ---------------------------------------------------------------------------


def hard_constraints(candidate: Candidate, *, max_minutes: float | None = None,
                     max_meters: float | None = None, keywords: str = "") -> bool:
    """H1-H6 after coordinate/route parsing (H1/H2 are already enforced)."""
    poi = candidate.poi
    return (
        poi.city_state != "mismatch"
        and (max_minutes is None or candidate.duration_s <= max_minutes * 60)
        and (max_meters is None or candidate.distance_m <= max_meters)
        and is_type_relevant(poi, keywords)
    )


def sort_key(candidate: Candidate, prefs: Sequence[str], keywords: str = "") -> tuple[Any, ...]:
    parts: list[Any] = []
    for pref in prefs:
        poi = candidate.poi
        if pref == "distance":
            parts.append((candidate.duration_s, candidate.distance_m))
        elif pref == "type":
            parts.append((type_rank(poi, keywords),))
        elif pref == "rating":
            parts.append((0, -poi.rating) if poi.rating is not None else (1, 0.0))
        elif pref == "cost":
            parts.append((0, poi.cost) if poi.cost is not None else (1, 0.0))
        else:
            raise ValueError(f"unknown preference: {pref}")
    parts.extend([candidate.duration_s, candidate.distance_m, candidate.poi.id])
    return tuple(parts)


def rank(candidates: Iterable[Candidate], prefs: Sequence[str] = (),
         keywords: str = "") -> list[Candidate]:
    chosen = tuple(prefs) if prefs else DEFAULT_PREFS
    return sorted(candidates, key=lambda item: sort_key(item, chosen, keywords))


# ---------------------------------------------------------------------------
# client wrapper / pipeline
# ---------------------------------------------------------------------------


class RetryingClient:
    """Retries transient failures once; records every attempt."""

    def __init__(self, client: Any, max_attempts: int = 2, budget: int = 5) -> None:
        self._client = client
        self._max_attempts = max_attempts
        self._budget = budget
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.retries = 0

    def call(self, tool: str, arguments: dict[str, Any]) -> Mapping[str, Any]:
        last: ToolFailure | None = None
        for attempt in range(1, self._max_attempts + 1):
            self.calls.append((tool, dict(arguments)))
            try:
                response = self._client.call(tool, arguments)
                parse_envelope(tool, response)  # validate envelope shape early
                return response
            except ToolFailure as failure:
                last = failure
                if failure.kind != "transient" or self.retries >= self._budget:
                    raise
                if attempt == self._max_attempts:
                    raise
                self.retries += 1
        assert last is not None
        raise last


def pick_radius(max_minutes: float | None, max_meters: float | None) -> int:
    """Radius in metres; with both limits the stricter (smaller) radius wins."""
    limits: list[int] = []
    if max_minutes is not None:
        limits.append(math.ceil(80.0 * max_minutes * 1.5 / 100.0) * 100)
    if max_meters is not None:
        limits.append(int(round(max_meters * 1.5)))
    if not limits:
        return 1000
    raw = min(limits)
    return int(min(30000, max(500, raw)))


def _resolve_origin(client: RetryingClient, city: str, origin_coord: Any,
                    origin_address: str) -> tuple[Origin, list[str]]:
    notes: list[str] = []
    if origin_coord:
        return Origin(parse_coord(origin_coord), "input"), notes

    if not origin_address:
        raise DataError("缺少可用起点：既没有坐标也没有可地理编码的地址")

    body = parse_envelope(
        "maps_geo",
        client.call("maps_geo", {"address": origin_address, "city": city}),
    )
    hits = parse_geo(body)
    if not hits:
        raise DataError("起点地址无法地理编码")

    in_city = [hit for hit in hits if cities_match(city, hit.get("city")) is True
               or cities_match(city, hit.get("province")) is True]
    if not in_city:
        raise DataError("地理编码结果不在请求城市内")
    hit = in_city[0]
    coord = parse_coord(_text(hit.get("location")))
    level = _text(hit.get("level"))
    address = _text(hit.get("province")) + _text(hit.get("city")) + _text(hit.get("district")) + _text(hit.get("street"))
    origin = Origin(coord=coord, source="maps_geo", address=address or origin_address, level=level)
    # `level` enum is not documented in our sources, so use a substring heuristic only.
    if level and any(token in level for token in ("国家", "省", "市", "区县")):
        notes.append(f"起点为近似位置（level={level}）")
    return origin, notes


def _collect_stubs(client: RetryingClient, origin: Origin, keywords: str, city: str,
                   radius: int, notes: list[str], failures: list[str]) -> list[PoiStub]:
    try:
        body = parse_envelope(
            "maps_around_search",
            client.call("maps_around_search", {
                "location": origin.coord.as_param(), "keywords": keywords, "radius": str(radius),
            }),
        )
        stubs = parse_search(body)
    except (ToolFailure, DataError) as failure:
        stubs = []
        notes.append("周边搜索不可用，已回退关键词搜索")
        failures.append(str(failure))

    if not stubs:
        try:
            body = parse_envelope(
                "maps_text_search",
                client.call("maps_text_search", {"keywords": keywords, "city": city}),
            )
            stubs = parse_search(body)
            if "周边搜索不可用" not in " ".join(notes):
                notes.append("周边搜索无结果，已回退关键词搜索")
        except (ToolFailure, DataError) as failure:
            failures.append(str(failure))
            stubs = []
    return dedupe_stubs(stubs)


def run(client: Any, *, city: str, keywords: str, origin_coord: Any = None,
        origin_address: str = "", max_minutes: float | None = None,
        max_meters: float | None = None, limit: int = 3,
        prefs: Sequence[str] = ()) -> Result:
    """Execute the documented pipeline against an injected MCP client."""
    retrying = RetryingClient(client)
    result = Result()
    try:
        origin, origin_notes = _resolve_origin(retrying, city, origin_coord, origin_address)
    except (CoordError, DataError, ToolFailure) as error:
        result.failures.append(str(error))
        result.calls = retrying.calls
        return result
    result.origin = origin
    result.notes.extend(origin_notes)

    wanted = max(0, min(limit, MAX_RESULTS))
    if wanted == 0:
        result.calls = retrying.calls
        return result
    if not keyword_type_tokens(keywords):
        result.notes.append(f"关键词「{keywords}」无法映射到已知 POI 类型，类型未核实")
    radii = [pick_radius(max_minutes, max_meters)]
    if max_minutes is None and max_meters is None:
        radii = [1000, 2000, 4000]

    accepted: list[Candidate] = []
    seen: set[str] = set()
    detail_calls = 0
    walk_calls = 0
    for radius in radii:
        stubs = [stub for stub in _collect_stubs(retrying, origin, keywords, city, radius,
                                                 result.notes, result.failures)
                 if stub.id not in seen]
        if not stubs:
            break
        seen.update(stub.id for stub in stubs)
        pois: list[Poi] = []
        for stub in stubs[:10]:
            if detail_calls >= 10:
                break
            detail_calls += 1
            try:
                body = parse_envelope("maps_search_detail",
                                      retrying.call("maps_search_detail", {"id": stub.id}))
                poi = parse_detail(body, requested_id=stub.id,
                                   fallback_typecode=stub.typecode)
            except (ToolFailure, DataError) as error:
                result.failures.append(f"{stub.name or stub.id}({stub.id}): {error}")
                continue
            poi.city_state = city_state(poi, city)
            if poi.city_state == "mismatch":
                result.notes.append(f"{poi.name}：跨城市，已排除")
                continue
            if poi.city_state == "unknown":
                result.notes.append(f"{poi.name}：城市未核实")
            if not is_type_relevant(poi, keywords):
                result.notes.append(f"{poi.name}：类型与「{keywords}」不符，已排除")
                continue
            pois.append(poi)

        candidates: list[Candidate] = []
        for poi in dedupe_pois(pois):
            if walk_calls >= 10:
                break
            walk_calls += 1
            try:
                body = parse_envelope(
                    "maps_direction_walking",
                    retrying.call("maps_direction_walking", {
                        "origin": origin.coord.as_param(),
                        "destination": poi.coord.as_param(),
                    }),
                )
                route = parse_route(body, origin.coord, poi.coord)
            except (ToolFailure, DataError) as error:
                result.failures.append(f"{poi.name}({poi.id}): {error}")
                continue
            candidate = Candidate(poi=poi, distance_m=route.distance_m, duration_s=route.duration_s)
            if not hard_constraints(candidate, max_minutes=max_minutes,
                                    max_meters=max_meters, keywords=keywords):
                continue
            candidates.append(candidate)

        accepted = dedupe_candidates(accepted + candidates)
        if any("回退关键词搜索" in note for note in result.notes):
            break
        if detail_calls >= 10:
            break
        if len(accepted) >= wanted:
            break

    result.items = rank(dedupe_candidates(accepted), prefs, keywords=keywords)[:wanted]
    result.calls = retrying.calls
    if retrying.retries:
        result.notes.append(f"发生瞬时错误重试 {retrying.retries} 次")
    if not result.items:
        result.failures.append("未找到符合条件的地点")
    return result