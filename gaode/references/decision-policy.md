# 判定与排序规则（伪代码）

本文件是 `SKILL.md` §4–§6 的可执行化描述。`tests/policy.py` 是它的参考实现，仅用于**模拟测试**，不代表真实大模型在真实高德环境下的输出。

## 1. 主流程

```text
输入: city, origin(坐标或地址), keywords, limit, max_walk_minutes, max_walk_meters, prefs

1. origin_coord = 输入坐标 ? validate(coord) : geo_resolve(address, city)
   失败 -> 停止("缺少可用起点")
2. radius = pick_radius(max_walk_minutes, max_walk_meters)   # 两者都有时取较小值
3. stubs = call_with_retry(around_search, {location: origin_coord, keywords, radius})
   失败/空 -> stubs = call_with_retry(text_search, {keywords, city})   # 记录回退；回退后不再扩半径
   仍空/失败 -> 输出 "未找到" + 失败环节
   结果不足 3 且未回退、未设上限 -> 扩大半径重试（最多 2 次），已见 id 不重复处理
4. stubs = dedupe_by_id_and_name(stubs)[:10]
5. for stub in stubs:
      detail = call_with_retry(search_detail, {id: stub.id})
      失败/缺 id/缺坐标/非法/id 不一致 -> 淘汰, 记录原因
      poi = parse_detail(detail); poi.typecode = detail.typecode or stub.typecode
      poi.city_verified = city_match(poi, city)   # 只用 city 与地址，不用 province
      H6 类型不符 -> 淘汰, 记录 "类型不符"（不调步行）
      跨城 -> 淘汰, 记录 "跨城市"
6. pois = dedupe_by_name_50m_and_typecode(pois)     # 不同 typecode 不合并
7. for poi in pois:
      route = call_with_retry(direction_walking, {origin: origin_coord, destination: poi.coord})
      失败/数值非法/回显不符 -> 淘汰, 记录 "路线不可用"
      poi.distance_m, poi.duration_s = route
8. candidates = [p for p in pois if hard_constraints(p, max_walk_minutes, max_walk_meters, keywords)]
9. accepted = dedupe_across_radii(accepted + candidates)  # 不只看 seen id
10. ordered = stable_sort(accepted, prefs or DEFAULT_PREFS)
11. output ordered[:min(limit, 3)] + 说明(数量不足/未核实/回退/重试)
```

`DEFAULT_PREFS = (distance, type, rating, cost)`：距离/耗时 → 类型精确度 → 评分 → 人均价格；缺评分/价格只排最后，不编造值。

## 2. 数值解析

```text
parse_number(v):
    if isinstance(v, bool): return None          # 布尔不是数值
    if isinstance(v, (int, float)): return float(v)
    if isinstance(v, str) and re.fullmatch(r"-?\d+(\.\d+)?", v.strip()):
        return float(v.strip())                  # 负号合法；负的距离/时长随后被判无效
    return None                                   # "", "[]", "15分钟", "1.2km", None 全部无效

parse_detail(payload):
    require payload["id"] is a non-empty string   # 缺 id -> 不可信, 拒绝
    require payload["location"] parses as lng,lat
    city = payload.get("city")                    # 可能为 []
    typecode = payload.get("typecode") or 搜索候选的 typecode
    # 0.0.8 详情没有 province / typecode 字段

parse_route(payload):
    paths = payload["route"]["paths"]             # 缺失 -> 无效
    chosen = min(paths, key=(duration, distance, index))   # 全部可按 §4.4 解析的候选
    distance = parse_number(chosen["distance"])   # 米, 字符串或数字均可
    duration = parse_number(chosen["duration"])   # 秒, 字符串或数字均可
    require distance is not None and distance >= 0
    require duration is not None and duration > 0
    require echo_ok(payload["route"]["origin"], payload["route"]["destination"], 0.001)
```

## 3. 硬约束

```text
hard_constraints(p, max_min, max_m, keywords):
    return (p.coord_valid
        and p.route_valid
        and p.city != MISMATCH
        and (max_min is None or p.duration_s <= max_min * 60)
        and (max_m is None or p.distance_m <= max_m)
        and type_relevant(p, keywords))          # H6

type_relevant(p, keywords):
    tokens = 已知类型词的同义词集合(keywords)
    if not tokens: return True                   # 无法判断 -> 不淘汰
    return any(t in name(p) for t in tokens)
        or any(t in type(p) for t in tokens)
        or typecode_prefix_matches(p, keywords)
```

城市判定三态：`MATCH` / `MISMATCH` / `UNKNOWN`（保留并标注"城市未核实"）。

## 4. 稳定排序

```text
pref_keys = {
  "distance": lambda p: (p.duration_s, p.distance_m),        # 升序
  "type":     lambda p: (type_rank(p, keywords),),           # 0 精确 -> 3 宽松 -> 5 无法判断
  "rating":   lambda p: (0, -p.rating) if p.rating is not None else (1, 0),  # 有值优先, 高→低
  "cost":     lambda p: (0, p.cost)    if p.cost   is not None else (1, 0),  # 有值优先, 低→高
}
DEFAULT_PREFS = ("distance", "type", "rating", "cost")
key(p) = tuple(part for pref in (prefs or DEFAULT_PREFS)
               for part in pref_keys[pref](p)) + (p.duration_s, p.distance_m, p.id)
stable_sort(candidates, key=key)
```

- 多偏好 = 字典序多键，不是加权求和。
- 最后一级 `id` 保证全序：相同输入重复执行顺序完全一致。
- "安静/亲子/环境/排队/服务"没有字段，不产生排序键，只在回答中标注"未核实"。

## 5. 去重

```text
same_place(a, b):
    if a.id == b.id: return True
    归一化名称相同 and haversine(a, b) <= 50m
        and (a.typecode 为空 or b.typecode 为空 or a.typecode == b.typecode)
    # 不同非空 typecode -> 不同业态, 不合并
    # 两边都无 typecode 且地址明显不同(互不包含) -> 视为不同门店

dedupe_stubs(stubs):
    按 id 去重（保留字段更完整者）
    同名且地址完全相同 -> 去重

dedupe_pois / dedupe_candidates(items):
    按 same_place 去重
    保留信息更完整者：有 rating/cost/open_time > 有地址 > 有 typecode > 先出现
    把另一条缺失的可选字段补进来，不用缺失值覆盖已验证值
    跨半径累计 accepted 时再次执行（不能只依赖 seen id）
归一化名称: 全角转半角, 去所有空白与 -·•()（）[]【】, 小写
```

球面距离仅用于去重，不进入回答，也不得替代步行距离。

## 6. 重试分类

```text
分类按独立 token / 独立 HTTP 状态码匹配，禁止子串匹配：
TRANSIENT = info == UNKNOWN_ERROR, HTTP 5xx 独立数字, timeout/network/socket/ECONNRESET/ETIMEDOUT/internal error, 超时/网络
RATE_LIMIT = ACCESS_TOO_FREQUENT CUQPS_HAS_EXCEEDED_THE_LIMIT ABROAD_DAILY_QUERY_OVER_LIMIT
DETERMINISTIC = INVALID_USER_KEY DAILY_QUERY_OVER_LIMIT SERVICE_NOT_AVAILABLE
                INSUFFICIENT_ABROAD_PRIVILEGES OUT_OF_SERVICE ILLEGAL_CONTENT
                INVALID_PARAMS 参数错误 超出范围 不支持
# 例: "POI 5001 not found" 是确定性错误，不能因含 "500" 当 5xx

call_with_retry(tool, args):
    for attempt in (1, 2):
        resp = call(tool, args)
        if not body.isError and body.text is JSON: return parsed
        kind = classify(body.text)          # 按 info 文本, 不是数字 infocode
        if kind == "transient": retry once  # 仅超时/网络/5xx 立即重试
        if kind == "rate_limited": raise     # 不自动重试；需 >=60s 冷却, 说明后结束
        raise                                # deterministic / 无法归类: 不重试
    raise ToolFailure(retry_exhausted)
```

## 7. 回退链与预算

```text
around_search 失败/空 -> text_search（记录"已回退"）
detail 失败 / 缺 id -> 淘汰该候选
H6 类型不符 -> 淘汰该候选，不调步行
walking 失败 -> 淘汰该候选
geo 失败/空 -> 停止（不换城市/不猜坐标）
半径: 只有时间上限或只有距离上限时用对应公式；两者都有时取较小值；无上限时 1000/2000/4000
预算: geo<=1, around_search<=3, text_search<=1, detail<=10, walking<=10,
      单次调用<=2 次, 整轮重试<=5
```

## 8. 与测试的对应

| 规则 | 测试 |
| --- | --- |
| 坐标解析/越界/负坐标/拒绝换序 | `test_policy.py::TestCoord` |
| 字符串/数字米秒、无效数值、多路径、回显 | `test_policy.py::TestRoute` |
| 详情字段、缺 id、`biz_ext` 缺失与空值 | `test_policy.py::TestDetail` |
| 城市后缀、直辖市 `[]` 用地址、无 province | `test_policy.py::TestCityRules`、`test_scenarios.py::TestHardConstraints` |
| 去重、跨半径去重、不同 typecode、字段合并 | `test_policy.py::TestDedupeAndRank`、`test_scenarios.py::TestDedupeAndErrors` |
| H6 类型约束、咖啡馆反例 | `test_policy.py::TestTypeConstraint`、`test_scenarios.py::TestHardConstraints` |
| 默认排序：距离→类型→评分→价格 | `test_policy.py::TestDedupeAndRank` |
| 硬约束边界、最多 3 个、预算 | `test_scenarios.py::TestHardConstraints`、`TestBudget` |
| 半径计算与时间/距离交集 | `test_policy.py::TestRadius`、`test_scenarios.py::TestOriginAndPreferences` |
| 回退、isError、瞬时/限流/确定性错误 | `test_scenarios.py::TestDedupeAndErrors`、`test_mock_protocol.py` |
| 工具契约一致性（完整 12 / 使用 5） | `test_mock_protocol.py`（对照 `official_contract.json`） |
| 文档约束 | `test_skill_contract.py` |
