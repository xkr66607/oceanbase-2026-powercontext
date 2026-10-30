"""Synthetic fixtures for the mock Amap MCP harness.

Every POI name, coordinate, distance and duration here is FABRICATED for testing.
No fixture value comes from Amap, and none of these places should be treated as real.
The only non-synthetic content is the tool schema in ``official_contract.json``.
"""

from __future__ import annotations

import json

ORIGIN_LNG, ORIGIN_LAT = 116.481488, 39.990464
ORIGIN_COORD = f"{ORIGIN_LNG:.6f},{ORIGIN_LAT:.6f}"

# Synthetic offsets around the synthetic origin (not survey data).
COORDS = {
    "A": (116.483000, 39.991500),
    "B": (116.475000, 39.988000),
    "C": (116.490000, 39.995000),
    "D": (116.470000, 39.980000),
    "E": (116.460000, 39.970000),
    "F": (116.483100, 39.991560),  # ~13 m from A, used for near-duplicate
    "G": (116.484000, 39.992000),
}


def c(lng: float, lat: float) -> str:
    return f"{lng:.6f},{lat:.6f}"


def coord_of(key: str) -> str:
    lng, lat = COORDS[key]
    return c(lng, lat)


SAMPLE_PHOTO = {"title": "门头照（合成占位）", "url": "https://example.invalid/photo.jpg"}


def stub(poi_id: str, name: str, address: str = "测试地址",
         typecode: str = "050000", photos: dict | None = None) -> dict:
    """Search-result shape from 0.0.8: photos is a single object, never an array."""
    return {
        "id": poi_id,
        "name": name,
        "address": address,
        "typecode": typecode,
        "photos": dict(photos) if photos is not None else dict(SAMPLE_PHOTO),
    }


def detail_body(poi_id: str, name: str, coord_key: str, *, city: str | list = "北京市",
                address: str = "北京市朝阳区测试路 1 号",
                type_: str = "餐饮服务;咖啡厅", location: str | None = None,
                biz: dict | None = None, photos: dict | None = None) -> dict:
    """Detail shape from 0.0.8: no province, no typecode; photos is one object."""
    body = {
        "id": poi_id,
        "name": name,
        "location": location if location is not None else coord_of(coord_key),
        "address": address,
        "business_area": "测试商圈",
        "city": city,
        "type": type_,
        "alias": [],
        "photos": dict(photos) if photos is not None else dict(SAMPLE_PHOTO),
    }
    body.update(biz or {})
    return body


def route_body(distance: str, duration: str, *, origin: str = ORIGIN_COORD,
               destination: str | None = None) -> dict:
    return {
        "route": {
            "origin": origin,
            "destination": destination or "",
            "paths": [{
                "distance": distance,
                "duration": duration,
                "steps": [{"instruction": "步行", "road": "测试路",
                           "distance": distance, "orientation": "北", "duration": duration}],
            }],
        }
    }


def ok(body: dict) -> dict:
    return {"body": body}


def err(text: str) -> dict:
    return {"error": text}


def scenario(*, around: list | None = None, text: list | None = None,
             geo: dict[str, list] | None = None, details: dict[str, list] | None = None,
             walking: dict[str, list] | None = None) -> dict:
    """Build a scenario dict consumed by mock_amap_server.py."""
    data = {
        "around_search": around if around is not None else [ok({"pois": []})],
        "text_search": text if text is not None else [ok({"suggestion": {}, "pois": []})],
        "geo": geo or {},
        "detail": details or {},
        "walking": walking or {},
    }
    return data


def write_scenario(path: str, data: dict) -> str:
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)
    return path