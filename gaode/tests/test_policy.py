"""Unit tests for the documented parsing / constraint / ordering rules.

These tests are pure Python: no subprocess, no network, no Amap data.
"""

from __future__ import annotations

import unittest

import policy


class TestCoord(unittest.TestCase):
    def test_accepts_canonical_lng_lat(self):
        coord = policy.parse_coord("116.481488,39.990464")
        self.assertAlmostEqual(coord.lng, 116.481488)
        self.assertAlmostEqual(coord.lat, 39.990464)
        self.assertEqual(coord.as_param(), "116.481488,39.990464")

    def test_tolerates_whitespace_around_components(self):
        self.assertAlmostEqual(policy.parse_coord(" 116.4 , 39.9 ").lat, 39.9)

    def test_rejects_swapped_beijing_coordinates(self):
        # 39.99 can be a latitude but 116.48 cannot: the pair must be refused, not fixed.
        with self.assertRaises(policy.CoordError):
            policy.parse_coord("39.990464,116.481488")

    def test_rejects_out_of_range_and_malformed(self):
        for raw in ("116.4", "116.4,", ",39.9", "116.4;39.9", "116.4,39.9,1",
                    "经度,纬度", "1.2公里,39", "", "[],[]"):
            with self.subTest(raw=raw), self.assertRaises(policy.CoordError):
                policy.parse_coord(raw)

    def test_rejects_non_string(self):
        for raw in (None, 116.4, ["116.4", "39.9"]):
            with self.subTest(raw=raw), self.assertRaises(policy.CoordError):
                policy.parse_coord(raw)

    def test_accepts_negative_western_southern_coordinates(self):
        coord = policy.parse_coord("-73.985656,-40.748433")
        self.assertAlmostEqual(coord.lng, -73.985656)
        self.assertAlmostEqual(coord.lat, -40.748433)

    def test_rejects_out_of_range_negative_and_malformed(self):
        for raw in ("-181,0", "0,-91", "--116,39", "-.5,39"):
            with self.subTest(raw=raw), self.assertRaises(policy.CoordError):
                policy.parse_coord(raw)

    def test_fullwidth_comma_is_not_silently_accepted(self):
        with self.assertRaises(policy.CoordError):
            policy.parse_coord("116.481488，39.990464")


class TestNumbers(unittest.TestCase):
    def test_units_are_numeric_strings(self):
        self.assertEqual(policy.parse_number("1560"), 1560.0)
        self.assertEqual(policy.parse_number(1560), 1560.0)
        self.assertEqual(policy.parse_number(" 210.5 "), 210.5)

    def test_rejects_non_numeric_and_booleans(self):
        for value in ("15分钟", "1.2公里", "", "[]", None, True, False, [], {}):
            with self.subTest(value=value):
                self.assertIsNone(policy.parse_number(value))

    def test_display_rules(self):
        self.assertEqual(policy.format_minutes(30), "不足 1 分钟")
        self.assertEqual(policy.format_minutes(600), "10 分钟")
        self.assertEqual(policy.format_distance(780), "780 米")
        self.assertEqual(policy.format_distance(1250.0), "1.2 公里")


class TestRoute(unittest.TestCase):
    def setUp(self):
        self.origin = policy.parse_coord(policy.parse_coord("116.481488,39.990464").as_param())

    def _route(self, distance, duration, origin="116.481488,39.990464"):
        return {"route": {"origin": origin, "destination": "116.483000,39.991500",
                          "paths": [{"distance": distance, "duration": duration, "steps": []}]}}

    def test_parses_meter_and_second_strings(self):
        route = policy.parse_route(self._route("780", "660"), self.origin)
        self.assertEqual(route.distance_m, 780.0)
        self.assertEqual(route.duration_s, 660.0)

    def test_picks_smallest_duration_then_distance(self):
        body = {"route": {"origin": "116.481488,39.990464",
                          "paths": [
                              {"distance": "1200", "duration": "1000"},
                              {"distance": "900", "duration": "900"},
                              {"distance": "800", "duration": "900"},
                          ]}}
        route = policy.parse_route(body, self.origin)
        self.assertEqual((route.duration_s, route.distance_m), (900.0, 800.0))

    def test_rejects_human_readable_values_instead_of_guessing(self):
        for distance, duration in (("1.2公里", "15分钟"), ("780", "15分钟"),
                                   ("", "660"), ("780", "0"), ("-5", "600")):
            with self.subTest(distance=distance, duration=duration):
                with self.assertRaises(policy.DataError):
                    policy.parse_route(self._route(distance, duration), self.origin)

    def test_accepts_number_typed_fields_too(self):
        body = {"route": {"origin": "116.481488,39.990464",
                          "paths": [{"distance": 780, "duration": 660}]}}
        route = policy.parse_route(body, self.origin)
        self.assertEqual((route.distance_m, route.duration_s), (780.0, 660.0))

    def test_rejects_empty_paths(self):
        with self.assertRaises(policy.DataError):
            policy.parse_route({"route": {"origin": "116.481488,39.990464", "paths": []}},
                               self.origin)

    def test_rejects_origin_echo_mismatch(self):
        with self.assertRaises(policy.DataError):
            policy.parse_route(self._route("780", "660", origin="116.400000,39.900000"), self.origin)


class TestDetail(unittest.TestCase):
    def test_reads_flattened_biz_ext(self):
        poi = policy.parse_detail({
            "id": "P1", "name": "测试地点", "location": "116.483000,39.991500",
            "address": "测试地址", "city": "北京市", "type": "咖啡厅",
            "rating": "4.5", "cost": "50", "open_time": "09:00-22:00",
        }, requested_id="P1")
        self.assertEqual(poi.rating, 4.5)
        self.assertEqual(poi.cost, 50.0)
        self.assertEqual(poi.open_time, "09:00-22:00")

    def test_nested_biz_ext_wins_and_empty_values_are_missing(self):
        poi = policy.parse_detail({
            "id": "P1", "name": "测试地点", "location": "116.483000,39.991500",
            "rating": "3.0", "cost": [], "business_area": [], "alias": [],
            "biz_ext": {"rating": "4.8", "open_time": "-"},
        })
        self.assertEqual(poi.rating, 4.8)
        self.assertIsNone(poi.cost)
        self.assertIsNone(poi.open_time)
        self.assertEqual(poi.address, "")

    def test_rating_out_of_range_is_unverified(self):
        poi = policy.parse_detail({"id": "P1", "name": "x", "location": "116.4,39.9",
                                   "rating": "99"})
        self.assertIsNone(poi.rating)

    def test_default_detail_has_no_biz_ext(self):
        # 0.0.8 never requests extensions=all, so ratings normally never arrive.
        poi = policy.parse_detail({"id": "P1", "name": "x", "location": "116.4,39.9"})
        self.assertIsNone(poi.rating)
        self.assertIsNone(poi.cost)
        self.assertIsNone(poi.open_time)

    def test_missing_id_is_rejected(self):
        with self.assertRaises(policy.DataError):
            policy.parse_detail({"name": "x", "location": "116.4,39.9"})

    def test_id_mismatch_and_missing_location_raise(self):
        with self.assertRaises(policy.DataError):
            policy.parse_detail({"id": "P2", "name": "x", "location": "116.4,39.9"},
                                requested_id="P1")
        with self.assertRaises(policy.DataError):
            policy.parse_detail({"id": "P1", "name": "x", "location": []})


class TestCityRules(unittest.TestCase):
    def test_normalizes_suffixes(self):
        self.assertEqual(policy.normalize_city("北京市"), "北京")
        self.assertEqual(policy.normalize_city(" 北京市 "), "北京")
        self.assertEqual(policy.normalize_city([]), "")

    def test_municipality_uses_address_when_city_is_empty_list(self):
        # Real 0.0.8 detail has no `province`; a direct-controlled municipality
        # may still expose city=[] and put the city in the address.
        poi = policy.Poi(id="P1", name="x", coord=policy.parse_coord("116.4,39.9"),
                         city="", address="北京市朝阳区测试路 1 号")
        self.assertEqual(policy.city_state(poi, "北京"), "match")

    def test_detail_has_no_province_attribute(self):
        poi = policy.parse_detail({"id": "P1", "name": "x", "location": "116.4,39.9",
                                   "city": [], "address": "北京市朝阳区测试路 1 号"})
        self.assertFalse(hasattr(poi, "province"))
        self.assertEqual(policy.city_state(poi, "北京"), "match")

    def test_mismatch_is_detected(self):
        poi = policy.Poi(id="P1", name="x", coord=policy.parse_coord("116.4,39.9"),
                         city="廊坊市")
        self.assertEqual(policy.city_state(poi, "北京"), "mismatch")

    def test_unknown_when_no_city_data(self):
        poi = policy.Poi(id="P1", name="x", coord=policy.parse_coord("116.4,39.9"))
        self.assertEqual(policy.city_state(poi, "北京"), "unknown")


class TestDedupeAndRank(unittest.TestCase):
    def _poi(self, poi_id, name, coord, rating=None, cost=None,
             typecode="", type_=""):
        return policy.Poi(id=poi_id, name=name, coord=policy.parse_coord(coord),
                          rating=rating, cost=cost, typecode=typecode, type=type_)

    def test_dedupes_by_id_and_by_near_name(self):
        a = self._poi("P1", "测试咖啡 店", "116.481488,39.990464")
        b = self._poi("P1", "另一个名字", "116.490000,39.995000")
        c = self._poi("P2", "测试咖啡店", "116.481500,39.990470")  # ~1.5 m away
        d = self._poi("P3", "测试咖啡店", "116.490000,39.995000")  # far away
        kept = policy.dedupe_pois([a, b, c, d])
        self.assertEqual([poi.id for poi in kept], ["P1", "P3"])

    def test_different_typecodes_near_same_name_are_kept(self):
        coffee = self._poi("P1", "同名店", "116.481488,39.990464", typecode="050500")
        garage = self._poi("P2", "同名店", "116.481500,39.990470", typecode="010100")
        kept = policy.dedupe_pois([coffee, garage])
        self.assertEqual([poi.id for poi in kept], ["P1", "P2"])

    def test_address_disambiguates_when_typecodes_are_missing(self):
        first = self._poi("P1", "同名店", "116.481488,39.990464", type_="咖啡厅")
        second = self._poi("P2", "同名店", "116.481500,39.990470", type_="咖啡厅")
        first.address, second.address = "测试路 1 号", "测试路 2 号"
        self.assertEqual([poi.id for poi in policy.dedupe_pois([first, second])], ["P1", "P2"])

    def test_duplicate_merges_missing_optional_fields(self):
        sparse = self._poi("P1", "同名咖啡", "116.481488,39.990464", typecode="050500")
        rich = self._poi("P2", "同名咖啡", "116.481500,39.990470", rating=4.6,
                         cost=35.0, typecode="050500")
        kept = policy.dedupe_pois([sparse, rich])
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0].rating, 4.6)
        self.assertEqual(kept[0].cost, 35.0)

    def test_rank_by_distance_is_stable(self):
        near = policy.Candidate(poi=self._poi("P1", "近", "116.481488,39.990464"), distance_m=300, duration_s=180)
        far = policy.Candidate(poi=self._poi("P2", "远", "116.490000,39.995000"), distance_m=900, duration_s=900)
        self.assertEqual([item.poi.id for item in policy.rank([far, near])], ["P1", "P2"])

    def test_default_order_prefers_type_accuracy_when_distance_is_equal(self):
        exact = policy.Candidate(self._poi("P2", "咖啡馆", "116.481488,39.990464",
                                           type_="餐饮服务;咖啡厅"), 300, 180)
        name_match = policy.Candidate(self._poi("P1", "测试咖啡", "116.481488,39.990464",
                                                type_="餐饮服务;咖啡厅"), 300, 180)
        type_match = policy.Candidate(self._poi("P3", "测试站点", "116.481488,39.990464",
                                                type_="餐饮服务;咖啡厅"), 300, 180)
        ordered = policy.rank([type_match, exact, name_match], keywords="咖啡馆")
        self.assertEqual([item.poi.id for item in ordered], ["P2", "P1", "P3"])

    def test_default_order_falls_back_to_rating_then_cost(self):
        rated_high = policy.Candidate(self._poi("P3", "测试咖啡A", "116.481488,39.990464",
                                                rating=4.8, type_="餐饮服务;咖啡厅"), 300, 180)
        rated_low = policy.Candidate(self._poi("P1", "测试咖啡B", "116.481488,39.990464",
                                               rating=4.0, type_="餐饮服务;咖啡厅"), 300, 180)
        unrated_cheap = policy.Candidate(self._poi("P2", "测试咖啡C", "116.481488,39.990464",
                                                   cost=20.0, type_="餐饮服务;咖啡厅"), 300, 180)
        ordered = policy.rank([unrated_cheap, rated_low, rated_high], keywords="咖啡馆")
        self.assertEqual([item.poi.id for item in ordered], ["P3", "P1", "P2"])

        cheaper = policy.Candidate(self._poi("P4", "测试咖啡D", "116.481488,39.990464",
                                             rating=4.8, cost=20.0, type_="餐饮服务;咖啡厅"), 300, 180)
        pricey = policy.Candidate(self._poi("P5", "测试咖啡E", "116.481488,39.990464",
                                            rating=4.8, cost=60.0, type_="餐饮服务;咖啡厅"), 300, 180)
        ordered = policy.rank([pricey, cheaper], keywords="咖啡馆")
        self.assertEqual([item.poi.id for item in ordered], ["P4", "P5"])

    def test_rating_preference_puts_missing_last(self):
        a = policy.Candidate(self._poi("P1", "A", "116.481488,39.990464", rating=4.2), 300, 180)
        b = policy.Candidate(self._poi("P2", "B", "116.481488,39.990464", rating=4.8), 900, 900)
        c = policy.Candidate(self._poi("P3", "C", "116.481488,39.990464"), 100, 60)
        ordered = policy.rank([a, b, c], ["rating"])
        self.assertEqual([item.poi.id for item in ordered], ["P2", "P1", "P3"])

    def test_multi_preference_is_lexicographic_not_weighted(self):
        cheap_but_far = policy.Candidate(self._poi("P1", "A", "116.481488,39.990464", cost=20.0), 2000, 1500)
        near_but_pricey = policy.Candidate(self._poi("P2", "B", "116.481488,39.990464", cost=80.0), 300, 180)
        ordered = policy.rank([cheap_but_far, near_but_pricey], ["distance", "cost"])
        self.assertEqual([item.poi.id for item in ordered], ["P2", "P1"])

    def test_total_order_breaks_ties_by_poi_id(self):
        same = [policy.Candidate(self._poi(pid, "同名", "116.481488,39.990464"), 300, 180)
                for pid in ("P9", "P2", "P5")]
        ordered = policy.rank(list(reversed(same)))
        self.assertEqual([item.poi.id for item in ordered], ["P2", "P5", "P9"])


class TestTypeConstraint(unittest.TestCase):
    def _candidate(self, name, type_, typecode):
        poi = policy.Poi(id="P1", name=name, coord=policy.parse_coord("116.481488,39.990464"),
                         type=type_, typecode=typecode, address="北京市朝阳区测试路 1 号")
        return policy.Candidate(poi=poi, distance_m=300, duration_s=180)

    def test_coffee_query_rejects_gas_station(self):
        station = self._candidate("中国石化加油站", "汽车服务;加油站;加油站", "010100")
        self.assertFalse(policy.is_type_relevant(station.poi, "咖啡馆"))
        self.assertFalse(policy.hard_constraints(station, keywords="咖啡馆"))

    def test_coffee_query_accepts_name_and_type_synonyms(self):
        by_name = self._candidate("星巴克咖啡", "餐饮服务;咖啡厅", "050500")
        by_type = self._candidate("测试站点", "餐饮服务;咖啡厅", "050500")
        self.assertTrue(policy.is_type_relevant(by_name.poi, "咖啡馆"))
        self.assertTrue(policy.is_type_relevant(by_type.poi, "咖啡馆"))
        self.assertTrue(policy.hard_constraints(by_type, keywords="咖啡馆"))

    def test_typecode_hint_can_confirm_match(self):
        poi = self._candidate("测试站点", "", "050500").poi
        self.assertTrue(policy.is_type_relevant(poi, "咖啡馆"))

    def test_coffee_shop_is_not_a_restaurant_match(self):
        cafe = self._candidate("星巴克咖啡", "餐饮服务;咖啡厅", "050500")
        self.assertFalse(policy.is_type_relevant(cafe.poi, "餐厅"))

    def test_unknown_keyword_is_not_filtered_by_literal_matching(self):
        station = self._candidate("中国石化加油站", "汽车服务;加油站;加油站", "010100")
        self.assertTrue(policy.is_type_relevant(station.poi, "适合自习的地方"))
        self.assertTrue(policy.hard_constraints(station, keywords="适合自习的地方"))

    def test_generic_mall_query_does_not_get_misread_as_park(self):
        mall = self._candidate("万达广场", "购物服务;商场;购物中心", "060100")
        self.assertTrue(policy.is_type_relevant(mall.poi, "万达广场"))


class TestErrorClassification(unittest.TestCase):
    """The MCP layer surfaces Amap `info` strings, never numeric infocodes."""

    def test_invalid_key_is_deterministic(self):
        self.assertEqual(policy.classify_error("Geocoding failed: INVALID_USER_KEY"),
                         "deterministic")

    def test_rate_limit_is_not_an_immediate_retry(self):
        for text in ("Direction Walking failed: ACCESS_TOO_FREQUENT",
                     "Text Search failed: CUQPS_HAS_EXCEEDED_THE_LIMIT",
                     "Text Search failed: ABROAD_DAILY_QUERY_OVER_LIMIT"):
            with self.subTest(text=text):
                self.assertEqual(policy.classify_error(text), "rate_limited")

    def test_timeout_and_5xx_are_transient(self):
        for text in ("Direction Walking failed: Request timeout",
                     "Error: socket hang up ECONNRESET", "HTTP 503",
                     "Text Search failed: UNKNOWN_ERROR", "调用超时"):
            with self.subTest(text=text):
                self.assertEqual(policy.classify_error(text), "transient")

    def test_numeric_ids_are_not_mistaken_for_5xx(self):
        for text in ("Text Search failed: POI 5001 not found",
                     "Get poi detail failed: id=150030",
                     "Text Search failed: 20500"):
            with self.subTest(text=text):
                self.assertEqual(policy.classify_error(text), "deterministic")

    def test_daily_quota_is_deterministic(self):
        self.assertEqual(policy.classify_error("Text Search failed: DAILY_QUERY_OVER_LIMIT"),
                         "deterministic")

    def test_unknown_text_defaults_to_no_retry(self):
        self.assertEqual(policy.classify_error("something odd"), "deterministic")


class TestRadius(unittest.TestCase):
    def test_radius_from_time_limit(self):
        self.assertEqual(policy.pick_radius(15, None), 1800)
        self.assertEqual(policy.pick_radius(1, None), 500)

    def test_radius_from_distance_limit(self):
        self.assertEqual(policy.pick_radius(None, 800), 1200)

    def test_radius_uses_intersection_of_time_and_distance_limits(self):
        # 15 min -> 1800 m heuristic, 800 m -> 1200 m heuristic: stricter wins.
        self.assertEqual(policy.pick_radius(15, 800), 1200)
        # 5 min -> 600 m is stricter than 2000 m -> 3000 m.
        self.assertEqual(policy.pick_radius(5, 2000), 600)

    def test_radius_defaults_and_clamps(self):
        self.assertEqual(policy.pick_radius(None, None), 1000)
        # 30000 is this project's own guard, deliberately not an API claim.
        self.assertEqual(policy.pick_radius(None, 100000), 30000)


if __name__ == "__main__":
    unittest.main(verbosity=2)