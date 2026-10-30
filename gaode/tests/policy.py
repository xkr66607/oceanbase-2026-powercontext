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

NUMBER_RE = re.compile(r"^\d+(?:\.\d+)?$")
COORD_SPLIT_RE = re.compile(r"^[^,]+,[^,]+$")

TRANSIENT_PATTERNS = (
    "超时", "timeout", "网络", "network", "socket", "econnreset", "etimedout",
    "internal", "unknown_error", "500", "502", "503",
)
RATE_LIMIT_PATTERNS = (
    "access_too_frequent", "cuqps_has_exceeded_the_limit",
    "abroad_daily_query_over_limit", "访问过于频繁", "限流",
)
DETERMINISTIC_PATTERNS = (
    "invalid_user_key", "daily_query_over_limit", "service_not_available",
    "insufficient_abroad_privileges", "out_of_service", "illegal_content",
    "invalid_params", "userkey", "无效", "参数", "超出范围", "不支持", "unknown tool",
)

MAX_RESULTS = 3
DEDUPE_RADIUS_M = 50.0
ECHO_TOLERANCE_DEG = 0.001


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
    city: str = ""
    province: str = ""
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
    for value in (poi.city, poi.province):
        matched = cities_match(requested_city, value)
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
    """Classify by Amap `info` text; the MCP layer never exposes numeric infocodes."""
    lowered = (message or "").lower()
    if any(token in lowered for token in RATE_LIMIT_PATTERNS):
        return "rate_limited"
    if any(token in lowered for token in TRANSIENT_PATTERNS):
        return "transient"
    if any(token in lowered for token in DETERMINISTIC_PATTERNS):
        return "deterministic"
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


def parse_detail(body: Mapping[str, Any], requested_id: str = "") -> Poi:
    poi_id = _text(body.get("id"))
    if requested_id and poi_id and poi_id != requested_id:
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

    return Poi(
        id=poi_id,
        name=_text(body.get("name")),
        coord=coord,
        address=_text(body.get("address")),
        type=_text(body.get("type")),
        city=_text(body.get("city")),
        province=_text(body.get("province")),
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


def dedupe_pois(pois: Sequence[Poi]) -> list[Poi]:
    kept: list[Poi] = []
    for poi in pois:
        duplicate = False
        for other in kept:
            if poi.id == other.id:
                duplicate = True
                break
            if normalize_name(poi.name) and normalize_name(poi.name) == normalize_name(other.name):
                if haversine_m(poi.coord, other.coord) <= DEDUPE_RADIUS_M:
                    duplicate = True
                    break
        if not duplicate:
            kept.append(poi)
    return kept


# ---------------------------------------------------------------------------
# ordering
# ---------------------------------------------------------------------------


def sort_key(candidate: Candidate, prefs: Sequence[str]) -> tuple[Any, ...]:
    parts: list[Any] = []
    for pref in prefs:
        poi = candidate.poi
        if pref == "distance":
            parts.append((candidate.duration_s, candidate.distance_m))
        elif pref == "rating":
            parts.append((0, -poi.rating) if poi.rating is not None else (1, 0.0))
        elif pref == "cost":
            parts.append((0, poi.cost) if poi.cost is not None else (1, 0.0))
        else:
            raise ValueError(f"unknown preference: {pref}")
    parts.extend([candidate.duration_s, candidate.distance_m, candidate.poi.id])
    return tuple(parts)


def rank(candidates: Iterable[Candidate], prefs: Sequence[str] = ()) -> list[Candidate]:
    return sorted(candidates, key=lambda item: sort_key(item, prefs or ("distance",)))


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
    """Radius in metres.  30000 is this project's own guard, not a documented API cap."""
    if max_minutes is not None:
        raw = math.ceil(80.0 * max_minutes * 1.5 / 100.0) * 100
    elif max_meters is not None:
        raw = int(round(max_meters * 1.5))
    else:
        return 1000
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
                poi = parse_detail(body, requested_id=stub.id)
            except (ToolFailure, DataError) as error:
                result.failures.append(f"{stub.name or stub.id}({stub.id}): {error}")
                continue
            poi.city_state = city_state(poi, city)
            if poi.city_state == "mismatch":
                result.notes.append(f"{poi.name}：跨城市，已排除")
                continue
            if poi.city_state == "unknown":
                result.notes.append(f"{poi.name}：城市未核实")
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
            if max_minutes is not None and route.duration_s > max_minutes * 60:
                continue
            if max_meters is not None and route.distance_m > max_meters:
                continue
            candidates.append(Candidate(poi=poi, distance_m=route.distance_m, duration_s=route.duration_s))

        accepted.extend(candidates)
        if any("回退关键词搜索" in note for note in result.notes):
            break
        if detail_calls >= 10:
            break
        if len(accepted) >= wanted:
            break

    result.items = rank(accepted, prefs)[:wanted]
    result.calls = retrying.calls
    if retrying.retries:
        result.notes.append(f"发生瞬时错误重试 {retrying.retries} 次")
    if not result.items:
        result.failures.append("未找到符合条件的地点")
    return result