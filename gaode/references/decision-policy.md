# 判定与排序规则（伪代码）

本文件是 `SKILL.md` §4–§6 的可执行化描述。`tests/policy.py` 是它的参考实现，仅用于**模拟测试**，不代表真实大模型在真实高德环境下的输出。

## 1. 主流程

```text
输入: city, origin(坐标或地址), keywords, limit, max_walk_minutes, max_walk_meters, prefs

1. origin_coord = 输入坐标 ? validate(coord) : geo_resolve(address, city)
   失败 -> 停止("缺少可用起点")
2. radius = pick_radius(max_walk_minutes, max_walk_meters)   # 无上限时 1000/2000/4000
3. stubs = call_with_retry(around_search, {location: origin_coord, keywords, radius})
   失败/空 -> stubs = call_with_retry(text_search, {keywords, city})   # 记录回退；回退后不再扩半径
   仍空/失败 -> 输出 "未找到" + 失败环节
   结果不足 3 且未回退、未设上限 -> 扩大半径重试（最多 2 次），已见 id 不重复处理
4. stubs = dedupe_by_id_and_name(stubs)[:10]
5. for stub in stubs:
      detail = call_with_retry(search_detail, {id: stub.id})
      失败/缺坐标/非法/id 不一致 -> 淘汰, 记录原因
      poi = parse_detail(detail); poi.city_verified = city_match(poi, city)
      跨城 -> 淘汰, 记录 "跨城市"
6. pois = dedupe_by_name_and_50m(pois)
7. for poi in pois:
      route = call_with_retry(direction_walking, {origin: origin_coord, destination: poi.coord})
      失败/数值非法/回显不符 -> 淘汰, 记录 "路线不可用"
      poi.distance_m, poi.duration_s = route
8. candidates = [p for p in pois if hard_constraints(p, max_walk_minutes, max_walk_meters)]
9. ordered = stable_sort(candidates, prefs)
10. output ordered[:min(limit, 3)] + 说明(数量不足/未核实/回退/重试)
```

## 2. 数值解析

```text
parse_number(v):
    if isinstance(v, bool): return None          # 布尔不是数值
    if isinstance(v, (int, float)): return float(v)
    if isinstance(v, str) and re.fullmatch(r"\d+(\.\d+)?", v.strip()):
        return float(v.strip())
    return None                                   # "", "[]", "15分钟", "1.2km", None 全部无效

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
hard_constraints(p, max_min, max_m):
    return (p.coord_valid
        and p.route_valid
        and p.city != MISMATCH
        and (max_min is None or p.duration_s <= max_min * 60)
        and (max_m is None or p.distance_m <= max_m))
```

城市判定三态：`MATCH` / `MISMATCH` / `UNKNOWN`（保留并标注"城市未核实"）。

## 4. 稳定排序

```text
pref_keys = {
  "distance": lambda p: (p.duration_s, p.distance_m),        # 升序
  "rating":   lambda p: (0, -p.rating) if p.rating is not None else (1, 0),  # 有值优先, 高→低
  "cost":     lambda p: (0, p.cost)    if p.cost   is not None else (1, 0),  # 有值优先, 低→高
}
key(p) = tuple(part for pref in prefs for part in pref_keys[pref](p)) + (p.duration_s, p.distance_m, p.id)
stable_sort(candidates, key=key)
```

- 多偏好 = 字典序多键，不是加权求和。
- 最后一级 `id` 保证全序：相同输入重复执行顺序完全一致。
- "安静/亲子/环境/排队/服务"没有字段，不产生排序键，只在回答中标注"未核实"。

## 5. 去重

```text
dedupe(stubs_or_pois):
    按 id 去重（保留字段更完整者）
    若 归一化名称相同 且 haversine(a, b) <= 50m -> 视为同一地点
归一化名称: 全角转半角, 去所有空白与 -·•()（）[]【】, 小写
```

球面距离仅用于去重，不进入回答，也不得替代步行距离。

## 6. 重试分类

```text
TRANSIENT = 超时 timeout 网络 network socket ECONNRESET ETIMEDOUT internal UNKNOWN_ERROR 5xx 500 502 503
RATE_LIMIT = ACCESS_TOO_FREQUENT CUQPS_HAS_EXCEEDED_THE_LIMIT ABROAD_DAILY_QUERY_OVER_LIMIT 限流
DETERMINISTIC = INVALID_USER_KEY DAILY_QUERY_OVER_LIMIT SERVICE_NOT_AVAILABLE
                INSUFFICIENT_ABROAD_PRIVILEGES OUT_OF_SERVICE ILLEGAL_CONTENT
                INVALID_PARAMS 参数 超出范围 不支持

call_with_retry(tool, args):
    for attempt in (1, 2):
        resp = call(tool, args)
        if not body.isError and body.text is JSON: return parsed
        kind = classify(body.text)          # 按 info 文本, 不是数字 infocode
        if kind == "transient": retry once  # 仅超时/网络/5xx 立即重试
        if kind == "rate_limited": raise     # 需等待 >=60s, 不立即连发
        raise                                # deterministic / 无法归类: 不重试
    raise ToolFailure(retry_exhausted)
```

## 7. 回退链与预算

```text
around_search 失败/空 -> text_search（记录"已回退"）
detail 失败 -> 淘汰该候选
walking 失败 -> 淘汰该候选
geo 失败/空 -> 停止（不换城市/不猜坐标）
预算: geo<=1, around_search<=3, text_search<=1, detail<=10, walking<=10,
      单次调用<=2 次, 整轮重试<=5
```

## 8. 与测试的对应

| 规则 | 测试 |
| --- | --- |
| 坐标解析/越界/拒绝换序 | `test_policy.py::TestCoord` |
| 字符串/数字米秒、无效数值、多路径、回显 | `test_policy.py::TestRoute` |
| 详情字段、`biz_ext` 缺失与空值 | `test_policy.py::TestDetail` |
| 城市后缀、直辖市 `[]`、跨城 | `test_policy.py::TestCityRules`、`test_scenarios.py::TestHardConstraints` |
| 去重、稳定排序、多偏好 | `test_policy.py::TestDedupeAndRank` |
| 硬约束边界、最多 3 个、预算 | `test_scenarios.py::TestHardConstraints`、`TestBudget` |
| 半径计算 | `test_policy.py::TestRadius`、`test_scenarios.py::TestOriginAndPreferences` |
| 回退、isError、瞬时/限流/确定性错误 | `test_scenarios.py::TestDedupeAndErrors`、`test_mock_protocol.py` |
| 工具契约一致性 | `test_mock_protocol.py`（对照 `official_contract.json`） |
| 文档约束 | `test_skill_contract.py` |