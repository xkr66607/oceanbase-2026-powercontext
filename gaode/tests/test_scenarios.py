"""Scenario tests: the documented pipeline driven through the mock MCP server.

The mock speaks MCP JSON-RPC and returns the published envelope shape, but all POI
values are synthetic.  Passing these tests shows the documented rules produce the
documented outcome; it is not evidence about real Amap data.
"""

from __future__ import annotations

import unittest

import policy
from fixtures import (
    ORIGIN_COORD, coord_of, detail_body, err, ok, route_body, scenario, stub,
)
from mcp_client import MockMCPClient


def walking(*entries: tuple[str, str, str]) -> dict[str, list]:
    """entries: (coord_key, distance, duration)."""
    table: dict[str, list] = {}
    for key, distance, duration in entries:
        destination = coord_of(key)
        table[destination] = [ok(route_body(distance, duration, destination=destination))]
    return table


class ScenarioTest(unittest.TestCase):
    def run_pipeline(self, data: dict, **kwargs):
        client = MockMCPClient(data)
        try:
            client.initialize()
            result = policy.run(client, **kwargs)
            calls = client.calls()
        finally:
            client.close()
        return result, calls


class TestHappyPath(ScenarioTest):
    def base(self):
        pois = [("P-A", "测试咖啡A", "A", "180", "300"),
                ("P-B", "测试咖啡B", "B", "660", "780"),
                ("P-C", "测试咖啡C", "C", "930", "1150"),
                ("P-D", "测试咖啡D", "D", "1500", "1800")]
        around = [ok({"pois": [stub(pid, name) for pid, name, *_ in pois]})]
        detail = {pid: [ok(detail_body(pid, name, key))] for pid, name, key, *_ in pois}
        walk = walking(*[(key, dist, dur) for _, _, key, dur, dist in pois])
        return scenario(around=around, details=detail, walking=walk)

    def test_returns_at_most_three_sorted_by_walking_time(self):
        result, calls = self.run_pipeline(self.base(), city="北京", keywords="咖啡馆",
                                          origin_coord=ORIGIN_COORD)
        self.assertEqual([item.poi.id for item in result.items], ["P-A", "P-B", "P-C"])
        self.assertEqual([c["tool"] for c in calls],
                         ["maps_around_search"] + ["maps_search_detail"] * 4
                         + ["maps_direction_walking"] * 4)
        self.assertEqual(calls[0]["arguments"]["radius"], "1000")
        self.assertEqual(calls[0]["arguments"]["location"], ORIGIN_COORD)

    def test_user_limit_cannot_exceed_three(self):
        for limit, expected in ((5, 3), (3, 3), (1, 1), (0, 0)):
            with self.subTest(limit=limit):
                result, _ = self.run_pipeline(self.base(), city="北京", keywords="咖啡馆",
                                              origin_coord=ORIGIN_COORD, limit=limit)
                self.assertEqual(len(result.items), expected)


class TestHardConstraints(ScenarioTest):
    def test_walking_time_limit_uses_seconds(self):
        pois = [("P-A", "测试咖啡A", "A", "180", "300"),
                ("P-B", "测试咖啡B", "B", "600", "780"),   # exactly 10 minutes
                ("P-C", "测试咖啡C", "C", "601", "800"),   # one second over
                ("P-D", "测试咖啡D", "D", "1500", "1800")]
        around = [ok({"pois": [stub(pid, name) for pid, name, *_ in pois]})]
        detail = {pid: [ok(detail_body(pid, name, key))] for pid, name, key, *_ in pois}
        walk = walking(*[(key, dist, dur) for _, _, key, dur, dist in pois])
        result, calls = self.run_pipeline(
            scenario(around=around, details=detail, walking=walk),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD, max_minutes=10)
        self.assertEqual([item.poi.id for item in result.items], ["P-A", "P-B"])
        self.assertEqual(calls[0]["arguments"]["radius"], "1200")

    def test_walking_distance_limit_uses_meters(self):
        pois = [("P-A", "测试咖啡A", "A", "180", "300"),
                ("P-B", "测试咖啡B", "B", "900", "800"),   # exactly 800 m
                ("P-C", "测试咖啡C", "C", "930", "801")]
        around = [ok({"pois": [stub(pid, name) for pid, name, *_ in pois]})]
        detail = {pid: [ok(detail_body(pid, name, key))] for pid, name, key, *_ in pois}
        walk = walking(*[(key, dist, dur) for _, _, key, dur, dist in pois])
        result, _ = self.run_pipeline(
            scenario(around=around, details=detail, walking=walk),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD, max_meters=800)
        self.assertEqual([item.poi.id for item in result.items], ["P-A", "P-B"])

    def test_missing_detail_coordinate_is_excluded(self):
        around = [ok({"pois": [stub("P-A", "测试咖啡A"), stub("P-B", "测试咖啡B")]})]
        detail = {
            "P-A": [ok(detail_body("P-A", "测试咖啡A", "A"))],
            "P-B": [ok(detail_body("P-B", "测试咖啡B", "B", location=""))],
        }
        result, calls = self.run_pipeline(
            scenario(around=around, details=detail, walking=walking(("A", "300", "180"))),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD, limit=1)
        self.assertEqual([item.poi.id for item in result.items], ["P-A"])
        self.assertEqual(sum(1 for c in calls if c["tool"] == "maps_direction_walking"), 1)

    def test_swapped_detail_coordinate_is_excluded(self):
        around = [ok({"pois": [stub("P-A", "测试咖啡A"), stub("P-B", "测试咖啡B")]})]
        detail = {
            "P-A": [ok(detail_body("P-A", "测试咖啡A", "A"))],
            "P-B": [ok(detail_body("P-B", "测试咖啡B", "B", location="39.991500,116.483000"))],
        }
        result, _ = self.run_pipeline(
            scenario(around=around, details=detail, walking=walking(("A", "300", "180"))),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD, limit=1)
        self.assertEqual([item.poi.id for item in result.items], ["P-A"])
        self.assertTrue(any("P-B" in failure for failure in result.failures))

    def test_cross_city_poi_is_excluded_with_note(self):
        around = [ok({"pois": [stub("P-A", "测试咖啡A"), stub("P-B", "测试咖啡B")]})]
        detail = {
            "P-A": [ok(detail_body("P-A", "测试咖啡A", "A"))],
            "P-B": [ok(detail_body("P-B", "测试咖啡B", "B", city="廊坊市"))],
        }
        result, _ = self.run_pipeline(
            scenario(around=around, details=detail, walking=walking(("A", "300", "180"))),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD)
        self.assertEqual([item.poi.id for item in result.items], ["P-A"])
        self.assertTrue(any("跨城市" in note for note in result.notes))

    def test_gas_station_is_rejected_for_coffee_query(self):
        around = [ok({"pois": [
            stub("P-A", "测试咖啡A", typecode="050500"),
            stub("P-B", "中国石化加油站", typecode="010100"),
        ]})]
        detail = {
            "P-A": [ok(detail_body("P-A", "测试咖啡A", "A",
                                   type_="餐饮服务;咖啡厅"))],
            "P-B": [ok(detail_body("P-B", "中国石化加油站", "B",
                                   type_="汽车服务;加油站;加油站"))],
        }
        result, calls = self.run_pipeline(
            scenario(around=around, details=detail, walking=walking(("A", "300", "180"))),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD)
        self.assertEqual([item.poi.id for item in result.items], ["P-A"])
        self.assertEqual(sum(1 for c in calls if c["tool"] == "maps_direction_walking"), 1)
        self.assertTrue(any("类型" in note for note in result.notes))

    def test_detail_without_province_and_empty_city_uses_address(self):
        # Real 0.0.8 detail has no province; city may be [] for municipalities.
        around = [ok({"pois": [stub("P-A", "测试咖啡A")]})]
        detail = {"P-A": [ok(detail_body("P-A", "测试咖啡A", "A", city=[],
                                         address="北京市朝阳区测试路 1 号"))]}
        result, _ = self.run_pipeline(
            scenario(around=around, details=detail, walking=walking(("A", "300", "180"))),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD)
        self.assertEqual([item.poi.id for item in result.items], ["P-A"])
        self.assertFalse(any("城市未核实" in note for note in result.notes))

    def test_detail_without_id_is_rejected(self):
        around = [ok({"pois": [stub("P-A", "测试咖啡A")]})]
        body = detail_body("P-A", "测试咖啡A", "A")
        del body["id"]
        result, calls = self.run_pipeline(
            scenario(around=around, details={"P-A": [ok(body)]},
                     walking=walking(("A", "300", "180"))),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD)
        self.assertEqual(result.items, [])
        self.assertEqual(sum(1 for c in calls if c["tool"] == "maps_direction_walking"), 0)
        self.assertTrue(any("POI id" in failure for failure in result.failures))


class TestDedupeAndErrors(ScenarioTest):
    def test_duplicate_ids_and_near_duplicates_collapse(self):
        around = [ok({"pois": [
            stub("P-A", "测试咖啡A", "地址一"),
            stub("P-A", "测试咖啡A", "地址一"),
            stub("P-F", "测试咖啡A", "地址二"),  # ~13 m from A
        ]})]
        detail = {
            "P-A": [ok(detail_body("P-A", "测试咖啡A", "A", address="地址一"))],
            "P-F": [ok(detail_body("P-F", "测试咖啡A", "F", address="地址二"))],
        }
        result, calls = self.run_pipeline(
            scenario(around=around, details=detail, walking=walking(("A", "300", "180"))),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD, limit=1)
        self.assertEqual([item.poi.id for item in result.items], ["P-A"])
        self.assertEqual([c["arguments"]["id"] for c in calls if c["tool"] == "maps_search_detail"],
                         ["P-A", "P-F"])
        self.assertEqual(sum(1 for c in calls if c["tool"] == "maps_direction_walking"), 1)

    def test_unknown_keyword_is_kept_and_marked_unverified(self):
        around = [ok({"pois": [stub("P-A", "测试咖啡A")]})]
        detail = {"P-A": [ok(detail_body("P-A", "测试咖啡A", "A"))]}
        result, calls = self.run_pipeline(
            scenario(around=around, details=detail,
                     walking=walking(("A", "300", "180"))),
            city="北京", keywords="适合自习的地方", origin_coord=ORIGIN_COORD)
        self.assertEqual([item.poi.id for item in result.items], ["P-A"])
        self.assertEqual(sum(1 for c in calls if c["tool"] == "maps_direction_walking"), 1)
        self.assertTrue(any("类型未核实" in note for note in result.notes))

    def test_cross_radius_different_ids_same_name_near_are_deduped(self):
        # Radius 1 finds P-A; radius 2 finds a *different* id for the same place.
        # `seen` ids cannot catch this, so accepted records need global dedupe.
        around = [ok({"pois": [stub("P-A", "同名咖啡")]}),
                  ok({"pois": [stub("P-B", "同名咖啡")]}),
                  ok({"pois": []})]
        detail = {
            "P-A": [ok(detail_body("P-A", "同名咖啡", "A"))],
            "P-B": [ok(detail_body("P-B", "同名咖啡", "F"))],  # ~13 m from A
        }
        result, calls = self.run_pipeline(
            scenario(around=around, details=detail,
                     walking=walking(("A", "300", "180"), ("F", "330", "200"))),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD)
        self.assertEqual([item.poi.id for item in result.items], ["P-A"])
        self.assertEqual(sum(1 for c in calls if c["tool"] == "maps_search_detail"), 2)
        self.assertEqual(sum(1 for c in calls if c["tool"] == "maps_direction_walking"), 2)

    def test_transient_walking_error_is_retried_once(self):
        destination = coord_of("A")
        around = [ok({"pois": [stub("P-A", "测试咖啡A")]})]
        detail = {"P-A": [ok(detail_body("P-A", "测试咖啡A", "A"))]}
        walk = {destination: [err("Direction Walking failed: Request timeout"),
                              ok(route_body("300", "180", destination=destination))]}
        result, calls = self.run_pipeline(
            scenario(around=around, details=detail, walking=walk),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD, limit=1)
        self.assertEqual([item.poi.id for item in result.items], ["P-A"])
        self.assertEqual(sum(1 for c in calls if c["tool"] == "maps_direction_walking"), 2)
        self.assertTrue(any("重试" in note for note in result.notes))

    def test_deterministic_error_is_not_retried(self):
        around = [ok({"pois": [stub("P-A", "测试咖啡A")]})]
        detail = {"P-A": [ok(detail_body("P-A", "测试咖啡A", "A"))]}
        walk = {coord_of("A"): [err("Direction Walking failed: INVALID_USER_KEY")]}
        result, calls = self.run_pipeline(
            scenario(around=around, details=detail, walking=walk),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD, limit=1)
        self.assertEqual(result.items, [])
        self.assertEqual(sum(1 for c in calls if c["tool"] == "maps_direction_walking"), 1)
        self.assertTrue(result.failures)

    def test_around_failure_falls_back_to_keyword_search(self):
        around = [err("Around Search failed: INVALID_PARAMS")]
        text = [ok({"suggestion": {}, "pois": [stub("P-A", "测试咖啡A")]})]
        detail = {"P-A": [ok(detail_body("P-A", "测试咖啡A", "A"))]}
        result, calls = self.run_pipeline(
            scenario(around=around, text=text, details=detail, walking=walking(("A", "300", "180"))),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD)
        self.assertEqual([item.poi.id for item in result.items], ["P-A"])
        self.assertEqual([c["tool"] for c in calls][:2], ["maps_around_search", "maps_text_search"])
        self.assertTrue(any("回退" in note for note in result.notes))

    def test_rate_limited_walking_error_is_not_retried(self):
        around = [ok({"pois": [stub("P-A", "测试咖啡A")]})]
        detail = {"P-A": [ok(detail_body("P-A", "测试咖啡A", "A"))]}
        walk = {coord_of("A"): [err("Direction Walking failed: ACCESS_TOO_FREQUENT")]}
        result, calls = self.run_pipeline(
            scenario(around=around, details=detail, walking=walk),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD, limit=1)
        self.assertEqual(result.items, [])
        self.assertEqual(sum(1 for c in calls if c["tool"] == "maps_direction_walking"), 1)
        self.assertTrue(any("ACCESS_TOO_FREQUENT" in failure for failure in result.failures))

    def test_echo_mismatch_route_is_excluded(self):
        around = [ok({"pois": [stub("P-A", "测试咖啡A")]})]
        detail = {"P-A": [ok(detail_body("P-A", "测试咖啡A", "A"))]}
        bad = ok(route_body("300", "180", origin="116.400000,39.900000",
                            destination=coord_of("A")))
        result, _ = self.run_pipeline(
            scenario(around=around, details=detail, walking={coord_of("A"): [bad]}),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD)
        self.assertEqual(result.items, [])

    def test_destination_echo_mismatch_is_excluded(self):
        around = [ok({"pois": [stub("P-A", "测试咖啡A")]})]
        detail = {"P-A": [ok(detail_body("P-A", "测试咖啡A", "A"))]}
        bad = ok(route_body("300", "180", destination=coord_of("B")))
        result, _ = self.run_pipeline(
            scenario(around=around, details=detail, walking={coord_of("A"): [bad]}),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD, limit=1)
        self.assertEqual(result.items, [])

    def test_empty_search_stops_without_detail_calls(self):
        result, calls = self.run_pipeline(
            scenario(around=[ok({"pois": []})], text=[ok({"suggestion": {}, "pois": []})]),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD)
        self.assertEqual(result.items, [])
        self.assertEqual([c["tool"] for c in calls], ["maps_around_search", "maps_text_search"])


class TestOriginAndPreferences(ScenarioTest):
    def test_geocodes_origin_and_matches_municipality_by_geocode_province(self):
        geo = {"北京市朝阳区望京街道": [ok({"return": [
            {"province": "上海市", "city": "上海市", "district": "浦东新区",
             "location": "121.500000,31.200000", "level": "道路"},
            {"province": "北京市", "city": [], "district": "朝阳区",
             "location": ORIGIN_COORD, "level": "道路"},
        ]})]}
        around = [ok({"pois": [stub("P-A", "测试咖啡A")]})]
        detail = {"P-A": [ok(detail_body("P-A", "测试咖啡A", "A"))]}
        result, calls = self.run_pipeline(
            scenario(geo=geo, around=around, details=detail, walking=walking(("A", "300", "180"))),
            city="北京", keywords="咖啡馆", origin_address="北京市朝阳区望京街道")
        self.assertEqual(result.origin.source, "maps_geo")
        self.assertEqual(result.origin.coord.as_param(), ORIGIN_COORD)
        self.assertEqual(calls[0]["tool"], "maps_geo")

    def test_geocode_without_hit_stops_the_run(self):
        geo = {"不可以解析的地址": [ok({"return": []})]}
        result, calls = self.run_pipeline(
            scenario(geo=geo), city="北京", keywords="咖啡馆",
            origin_address="不可以解析的地址")
        self.assertEqual(result.items, [])
        self.assertEqual([c["tool"] for c in calls], ["maps_geo"])

    def test_rating_preference_orders_highest_first_and_missing_last(self):
        pois = [("P-A", "测试咖啡A", "A", "180", "300", {"rating": "4.2"}),
                ("P-B", "测试咖啡B", "B", "660", "780", {"rating": "4.8"}),
                ("P-C", "测试咖啡C", "C", "930", "1150", {})]
        around = [ok({"pois": [stub(pid, name) for pid, name, *_ in pois]})]
        detail = {pid: [ok(detail_body(pid, name, key, biz=biz))]
                  for pid, name, key, _, _, biz in pois}
        walk = walking(*[(key, dist, dur) for _, _, key, dur, dist, _ in pois])
        result, _ = self.run_pipeline(
            scenario(around=around, details=detail, walking=walk),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD, prefs=["rating"])
        self.assertEqual([item.poi.id for item in result.items], ["P-B", "P-A", "P-C"])

    def test_rating_preference_without_rating_data_falls_back_to_time(self):
        # 0.0.8 normally returns no rating; the documented fallback is walking time.
        pois = [("P-A", "测试咖啡A", "A", "660", "780"),
                ("P-B", "测试咖啡B", "B", "180", "300")]
        around = [ok({"pois": [stub(pid, name) for pid, name, *_ in pois]})]
        detail = {pid: [ok(detail_body(pid, name, key))] for pid, name, key, *_ in pois}
        walk = walking(*[(key, dist, dur) for _, _, key, dur, dist in pois])
        result, _ = self.run_pipeline(
            scenario(around=around, details=detail, walking=walk),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD, prefs=["rating"])
        self.assertEqual([item.poi.id for item in result.items], ["P-B", "P-A"])

    def test_radius_expands_when_candidates_are_insufficient(self):
        around = [ok({"pois": [stub("P-A", "测试咖啡A")]}),
                  ok({"pois": [stub("P-A", "测试咖啡A"), stub("P-B", "测试咖啡B")]}),
                  ok({"pois": [stub("P-A", "测试咖啡A"), stub("P-B", "测试咖啡B"),
                               stub("P-C", "测试咖啡C")]})]
        detail = {pid: [ok(detail_body(pid, name, key))] for pid, name, key in
                  (("P-A", "测试咖啡A", "A"), ("P-B", "测试咖啡B", "B"), ("P-C", "测试咖啡C", "C"))}
        result, calls = self.run_pipeline(
            scenario(around=around, details=detail,
                     walking=walking(("A", "300", "180"), ("B", "780", "660"), ("C", "1150", "930"))),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD)
        radii = [c["arguments"]["radius"] for c in calls if c["tool"] == "maps_around_search"]
        self.assertEqual(radii, ["1000", "2000", "4000"])
        self.assertEqual(len(result.items), 3)


class TestBudget(ScenarioTest):
    def test_text_fallback_does_not_expand_radius(self):
        # Once the keyword fallback is used, radius expansion stops (SKILL.md 5.1/5.5).
        around = [ok({"pois": []})]
        text = [ok({"suggestion": {}, "pois": [stub("P-A", "测试咖啡A")]})]
        detail = {"P-A": [ok(detail_body("P-A", "测试咖啡A", "A"))]}
        result, calls = self.run_pipeline(
            scenario(around=around, text=text, details=detail, walking=walking(("A", "300", "180"))),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD)
        self.assertEqual([item.poi.id for item in result.items], ["P-A"])
        self.assertEqual(sum(1 for c in calls if c["tool"] == "maps_around_search"), 1)
        self.assertEqual(sum(1 for c in calls if c["tool"] == "maps_text_search"), 1)
        self.assertEqual(sum(1 for c in calls if c["tool"] == "maps_search_detail"), 1)

    def test_detail_budget_is_ten(self):
        stubs = [stub(f"P-{index:02d}", f"测试咖啡{index}") for index in range(12)]
        detail = {item["id"]: [ok(detail_body(item["id"], item["name"], "A"))] for item in stubs}
        destination = coord_of("A")
        walk = {destination: [ok(route_body("300", "180", destination=destination))]}
        result, calls = self.run_pipeline(
            scenario(around=[ok({"pois": stubs})], details=detail, walking=walk),
            city="北京", keywords="咖啡馆", origin_coord=ORIGIN_COORD)
        self.assertEqual(sum(1 for c in calls if c["tool"] == "maps_search_detail"), 10)
        self.assertEqual(sum(1 for c in calls if c["tool"] == "maps_direction_walking"), 10)
        self.assertEqual(len(result.items), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)