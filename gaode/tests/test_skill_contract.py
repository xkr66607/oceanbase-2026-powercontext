"""Static contract tests for the Skill package itself.

These checks pin the audit fixes into the documents: tool names, coordinate format,
units, hard/soft ordering, dedupe, city guard, biz_ext, error/retry/fallback, the
three-result cap, install instructions, and the mock/real-test distinction.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_PATH = ROOT / "SKILL.md"
README_PATH = ROOT / "README.md"
CONTRACT_PATH = ROOT / "references" / "amap-mcp-contract.md"
POLICY_PATH = ROOT / "references" / "decision-policy.md"

OFFICIAL_TOOLS = {
    "maps_regeocode", "maps_geo", "maps_ip_location", "maps_weather",
    "maps_search_detail", "maps_bicycling", "maps_direction_walking",
    "maps_direction_driving", "maps_direction_transit_integrated",
    "maps_distance", "maps_text_search", "maps_around_search",
}
FIVE = ["maps_geo", "maps_around_search", "maps_text_search",
        "maps_search_detail", "maps_direction_walking"]


def read_bytes(path: Path) -> bytes:
    return path.read_bytes()


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def frontmatter(text: str) -> dict[str, str]:
    assert text.startswith("---\n"), "SKILL.md must start with YAML frontmatter"
    end = text.index("\n---", 4)
    block = text[4:end]
    fields: dict[str, str] = {}
    for line in block.splitlines():
        if not line.strip():
            continue
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields


class TestFiles(unittest.TestCase):
    def test_expected_files_exist(self):
        for path in (SKILL_PATH, README_PATH, CONTRACT_PATH, POLICY_PATH,
                     ROOT / "examples" / "mcp-config.json"):
            with self.subTest(path=path.name):
                self.assertTrue(path.is_file(), f"missing {path}")

    def test_utf8_without_bom_and_lf_only(self):
        for path in (SKILL_PATH, README_PATH, CONTRACT_PATH, POLICY_PATH):
            data = read_bytes(path)
            with self.subTest(path=path.name):
                self.assertFalse(data.startswith(b"\xef\xbb\xbf"), "BOM found")
                self.assertNotIn(b"\r\n", data, "CRLF found")
                data.decode("utf-8")

    def test_no_placeholders(self):
        for path in (SKILL_PATH, README_PATH, CONTRACT_PATH, POLICY_PATH):
            text = read_text(path)
            for token in ("TODO", "TBD", "FIXME", "待补充", "此处省略"):
                with self.subTest(path=path.name, token=token):
                    self.assertNotIn(token, text)


class TestFrontmatter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fields = frontmatter(read_text(SKILL_PATH))

    def test_name_and_description(self):
        self.assertEqual(self.fields.get("name"), "gaode-nearby-explorer")
        self.assertRegex(self.fields["name"], r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
        description = self.fields.get("description", "")
        self.assertGreaterEqual(len(description), 20)
        self.assertLessEqual(len(description), 1024)
        self.assertIn("最多推荐 3 个", description)

    def test_description_mentions_scope(self):
        description = self.fields["description"]
        self.assertIn("高德", description)
        self.assertIn("周边", description)


class TestSkillBody(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = read_text(SKILL_PATH)

    def test_no_invented_tool_names(self):
        mentioned = set(re.findall(r"\bmaps_[a-z][a-z0-9_]*\b", self.text))
        invented = mentioned - OFFICIAL_TOOLS
        self.assertEqual(invented, set(), f"invented tool names: {sorted(invented)}")
        for tool in FIVE:
            with self.subTest(tool=tool):
                self.assertIn(tool, self.text)

    def test_required_parameters_are_documented(self):
        for snippet in ('`address`', '`location`', '`keywords`', '`id`',
                        '`origin`', '`destination`', '`radius`'):
            with self.subTest(snippet=snippet):
                self.assertIn(snippet, self.text)

    def test_coordinate_format_is_unified(self):
        self.assertIn("`经度,纬度`", self.text)
        self.assertIn("lng,lat", self.text)
        self.assertIn("不得调换", self.text)
        self.assertIn("-90 ≤ lat ≤ 90", self.text)

    def test_search_results_have_no_coordinates(self):
        self.assertIn("**无坐标**", self.text)
        self.assertIn("唯一坐标来源", self.text)
        self.assertIn("每个候选", self.text)

    def test_walking_units_and_parsing(self):
        self.assertIn("单位**米**", self.text)
        self.assertIn("单位**秒**", self.text)
        self.assertIn("`paths[]`", self.text)
        self.assertIn("× 60", self.text)
        self.assertIn("四舍五入后的分钟数做比较", self.text)

    def test_max_three_results(self):
        self.assertGreaterEqual(len(re.findall(r"最多\s*3\s*个", self.text)), 2)
        for forbidden in ("最多 5 个", "最多5个", "推荐 4 个"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, self.text)

    def test_hard_constraints_soft_preferences_stable_order(self):
        for token in ("硬约束", "软偏好", "稳定排序", "字典序", "poi_id"):
            with self.subTest(token=token):
                self.assertIn(token, self.text)
        self.assertIn("不做加权求和", self.text)

    def test_dedupe_city_and_biz_ext(self):
        for token in ("去重", "城市一致性", "biz_ext", "extensions=all",
                      "跨城市", "城市未核实", "50 米"):
            with self.subTest(token=token):
                self.assertIn(token, self.text)

    def test_error_retry_and_fallback(self):
        for token in ("isError", "瞬时错误", "确定性错误", "限流", "回退",
                      "ACCESS_TOO_FREQUENT", "INVALID_USER_KEY", "重试 1 次"):
            with self.subTest(token=token):
                self.assertIn(token, self.text)

    def test_prohibitions_and_self_check(self):
        for token in ("禁止事项", "不得虚构", "直线距离", "交付前自检", "未核实"):
            with self.subTest(token=token):
                self.assertIn(token, self.text)

    def test_relative_references_exist(self):
        links = re.findall(r"\]\((references/[^)]+)\)", self.text)
        self.assertTrue(links, "SKILL.md should link its references")
        for link in links:
            with self.subTest(link=link):
                self.assertTrue((ROOT / link).is_file(), f"broken link {link}")


class TestReferences(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contract = read_text(CONTRACT_PATH)
        cls.policy = read_text(POLICY_PATH)

    def test_contract_records_exact_schemas(self):
        for snippet in ('"required": ["address"]', '"required": ["location"]',
                        '"required": ["keywords"]', '"required": ["id"]',
                        '"required": ["origin", "destination"]'):
            with self.subTest(snippet=snippet):
                self.assertIn(snippet, self.contract)

    def test_contract_records_inert_parameters(self):
        for token in ("不会转发", "types", "ciytes", "citylimit", "extensions=all"):
            with self.subTest(token=token):
                self.assertIn(token, self.contract)

    def test_contract_marks_unverified_items(self):
        self.assertIn("未取证", self.contract)
        self.assertIn("ACCESS_TOO_FREQUENT", self.contract)
        self.assertIn("UNKNOWN_ERROR", self.contract)
        self.assertIn("30000", self.contract)

    def test_policy_doc_matches_implementation_and_retry_classes(self):
        for token in ("字典序", "rate_limited", "transient", "dedupe",
                      "haversine", "p.id", "ACCESS_TOO_FREQUENT"):
            with self.subTest(token=token):
                self.assertIn(token, self.policy)


class TestReadme(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = read_text(README_PATH)

    def test_install_instructions(self):
        for token in ("npx -y @amap/amap-maps-mcp-server", "AMAP_MAPS_API_KEY",
                      "mcpServers", "tools/list"):
            with self.subTest(token=token):
                self.assertIn(token, self.text)

    def test_mock_and_real_distinction_is_explicit(self):
        for token in ("模拟", "真实", "不是真实高德"):
            with self.subTest(token=token):
                self.assertIn(token, self.text)

    def test_test_command_and_audit_mapping(self):
        for token in ("python -m unittest", "P0", "P1", "MEDIUM"):
            with self.subTest(token=token):
                self.assertIn(token, self.text)


class TestSecondRoundRegression(unittest.TestCase):
    """Pins the second-round audit fixes into the docs (not only the code)."""

    @classmethod
    def setUpClass(cls):
        cls.skill = read_text(SKILL_PATH)
        cls.contract = read_text(CONTRACT_PATH)
        cls.policy = read_text(POLICY_PATH)
        cls.readme = read_text(README_PATH)

    def test_full_tool_list_and_used_subset_are_distinguished(self):
        self.assertIn("12 个", self.skill)
        self.assertIn("只使用", self.skill)
        self.assertIn("full_tools_list", self.contract)
        self.assertIn("used_subset", self.contract)
        self.assertIn("完整 12", self.readme)

    def test_h6_type_constraint_and_no_overkill(self):
        for token in ("H6", "typecode", "明显不符", "误杀", "加油站", "广场", "公寓"):
            with self.subTest(token=token):
                self.assertIn(token, self.skill)

    def test_default_multilevel_ordering(self):
        self.assertRegex(self.skill,
                         r"距离/耗时.*类型精确度.*评分.*人均价格")
        self.assertIn("DEFAULT_PREFS", self.policy)

    def test_detail_realism(self):
        for token in ("没有 `province`", "没有 `typecode`", "没有 `id`"):
            with self.subTest(token=token):
                self.assertIn(token, self.skill)
        self.assertIn("详情没有 `province`", self.contract)

    def test_cross_radius_dedupe_is_documented(self):
        for token in ("跨半径", "`typecode` 不同", "不得只依赖"):
            with self.subTest(token=token):
                self.assertIn(token, self.skill)

    def test_low_items_are_documented(self):
        for token in ("负值", "较小者", "不自动重试", "photos", "5001"):
            with self.subTest(token=token):
                self.assertIn(token, self.skill)
        self.assertIn("0.0.8", self.readme)
        self.assertIn("@0.0.8", self.readme)


class TestNoSecrets(unittest.TestCase):
    def test_no_api_keys_in_package(self):
        for path in (SKILL_PATH, README_PATH, CONTRACT_PATH, POLICY_PATH,
                     ROOT / "examples" / "mcp-config.json"):
            text = read_text(path)
            with self.subTest(path=path.name):
                self.assertNotRegex(text, r"sk-[A-Za-z0-9]{10,}")
                self.assertNotRegex(text, r"(?:key|Key)=[A-Za-z0-9]{12,}")
                self.assertNotRegex(text, r"\b[0-9a-f]{32}\b")
                self.assertNotRegex(text, r"AKID[A-Za-z0-9]{10,}")


if __name__ == "__main__":
    unittest.main(verbosity=2)