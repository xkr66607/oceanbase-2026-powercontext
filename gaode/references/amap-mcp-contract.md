# 高德地图 MCP Server 工具契约（本项目使用的基线）

本文件把 `SKILL.md` 里引用的工具契约、返回信封和解析规则固定下来，避免运行时凭记忆猜参数。

## 1. 版本基线与验证方式

| 项目 | 值 |
| --- | --- |
| 包 | `@amap/amap-maps-mcp-server` |
| 版本 | `0.0.8`（抓取时为 npm `latest`；示例与测试均固定此版本） |
| MCP 协议 | `2024-11-05` |
| 服务端标识 | `mcp-server/amap-maps` / `0.1.0` |
| 启动方式 | `npx -y @amap/amap-maps-mcp-server@0.0.8`，环境变量 `AMAP_MAPS_API_KEY` |
| 传输 | stdio，换行分隔 JSON-RPC 2.0 |

验证记录（2026-10-30，本机）：

- 用上述命令启动**真实服务端进程**，完成 `initialize`、`tools/list`、三次 `tools/call`。
- `tools/list` 返回 12 个工具：`maps_regeocode`、`maps_geo`、`maps_ip_location`、`maps_weather`、`maps_search_detail`、`maps_bicycling`、`maps_direction_walking`、`maps_direction_driving`、`maps_direction_transit_integrated`、`maps_distance`、`maps_text_search`、`maps_around_search`。
- 完整 12 工具原始契约保存在 `tests/official_contract.json`（`scope: full_tools_list`、`tool_count: 12`），本 Skill 实际只使用 `used_subset` 中的 5 个；本文件第 2 节只展开这 5 个。
- 使用**无效占位 key** 调用 `maps_geo` / `maps_around_search` / `maps_direction_walking`，三者均返回
  `{"content":[{"type":"text","text":"… failed: INVALID_USER_KEY"}],"isError":true}`。
  这说明错误路径的真实形态是 **`isError: true` + 非 JSON 文本**。
- 该验证**没有**取得真实 POI 数据：没有可用 API Key，所有 POI/坐标/路线数值均为模拟测试数据，见 `tests/`。
- 工具契约另经独立核查复核（2026-10-30）。以下三项**未取证，本文与 `SKILL.md` 均不作断言**：`v3/place/around` 的 `radius` 官方默认值/上限、`v3/geocode/geo` 的 `level` 完整枚举、步行 `distance`/`duration` 的 JSON 值类型（字符串还是数字）。

> 若运行环境的服务端版本不同，以宿主实际 `tools/list` 返回为准；发现工具名、必填参数或字段与本文不一致时，按实际返回执行并在回答中说明差异，不得硬套本文。

## 2. 五个工具的参数契约（`inputSchema` 原文）

完整 12 个工具的逐字 schema 见 `tests/official_contract.json`；下面只展开本 Skill 使用的 5 个。

```json
{
  "name": "maps_geo",
  "description": "将详细的结构化地址转换为经纬度坐标。支持对地标性名胜景区、建筑物名称解析为经纬度坐标",
  "inputSchema": {
    "type": "object",
    "properties": {
      "address": {"type": "string", "description": "待解析的结构化地址信息"},
      "city": {"type": "string", "description": "指定查询的城市"}
    },
    "required": ["address"]
  }
}
```

```json
{
  "name": "maps_around_search",
  "description": "周边搜，根据用户传入关键词以及坐标location，搜索出radius半径范围的POI",
  "inputSchema": {
    "type": "object",
    "properties": {
      "keywords": {"type": "string", "description": "搜索关键词"},
      "location": {"type": "string", "description": "中心点经度纬度"},
      "radius": {"type": "string", "description": "搜索半径"}
    },
    "required": ["location"]
  }
}
```

```json
{
  "name": "maps_text_search",
  "description": "关键词搜，根据用户传入关键词，搜索出相关的POI",
  "inputSchema": {
    "type": "object",
    "properties": {
      "keywords": {"type": "string", "description": "搜索关键词"},
      "city": {"type": "string", "description": "查询城市"},
      "types": {"type": "string", "description": "POI类型，比如加油站"}
    },
    "required": ["keywords"]
  }
}
```

```json
{
  "name": "maps_search_detail",
  "description": "查询关键词搜或者周边搜获取到的POI ID的详细信息",
  "inputSchema": {
    "type": "object",
    "properties": {
      "id": {"type": "string", "description": "关键词搜或者周边搜获取到的POI ID"}
    },
    "required": ["id"]
  }
}
```

```json
{
  "name": "maps_direction_walking",
  "description": "步行路径规划 API 可以根据输入起点终点经纬度坐标规划100km 以内的步行通勤方案，并且返回通勤方案的数据",
  "inputSchema": {
    "type": "object",
    "properties": {
      "origin": {"type": "string", "description": "出发点经度，纬度，坐标格式为：经度，纬度"},
      "destination": {"type": "string", "description": "目的地经度，纬度，坐标格式为：经度，纬度"}
    },
    "required": ["origin", "destination"]
  }
}
```

要点（均为 0.0.8 代码级事实）：

- `radius`、`location`、`origin`、`destination` 都是 **string**；传数字可能被服务端拒绝或触发隐式转换。
- `maps_geo` 的 `city` **声明了但不会转发**：`handleGeo` 只 append `key`/`address`/`source`。因此它不能用于限定城市。
- `maps_text_search` 的 `types` **声明了但从未使用**；其 handler 解构的是 schema 里没有的 `citylimit`，不传时按 `"false"` 发送。因此不要依赖类型过滤，城市过滤也必须自己校验。
- `maps_around_search` 的 `radius` 服务端默认 `"1000"`、`keywords` 默认 `""`；两个都显式传，避免拿到未过滤结果。
- 两个搜索接口的 POI 只有 `id/name/address/typecode/photos`，**没有 `location`**；`maps_text_search` 的 `suggestion.ciytes` 是官方实现的拼写错误（API 字段是 `cities`），实际恒为 `[]`，不要使用。

## 3. 返回信封

成功：

```json
{"content": [{"type": "text", "text": "{\"pois\": [...]}"}], "isError": false}
```

失败（真实观测）：

```json
{"content": [{"type": "text", "text": "Around Search failed: INVALID_USER_KEY"}], "isError": true}
```

- 成功时 `content[0].text` 是 **JSON 字符串**，需二次解析。
- 失败时 `content[0].text` 是普通错误文本，形如 `<Stage> failed: <info>` 或 `Error: <message>`。
- 空结果是成功（`isError: false` + 空数组），必须与失败区分。

## 4. 各工具的响应结构（字段层级来自官方实现）

> 下列数值均为**占位符**，不是真实高德数据，只用于说明层级。

### 4.1 `maps_geo`

```json
{
  "return": [
    {
      "country": "中国",
      "province": "<省>",
      "city": "<市；直辖市可能为 []>",
      "citycode": "<城市区号>",
      "district": "<区县>",
      "street": "<街道>",
      "number": "<门牌>",
      "adcode": "<行政区编码>",
      "location": "<lng>,<lat>",
      "level": "<匹配级别>"
    }
  ]
}
```

- 顶层键名就是字面量 `return`（不是 `results`）。
- `location` 为 `经度,纬度`。
- `city` 在直辖市等场景可能是空数组 `[]`；不能把 `[]` 当城市名。
- `city` 入参不会转发给高德，不能指望它消歧。

### 4.2 `maps_around_search`

```json
{"pois": [{"id": "<POI ID>", "name": "<名称>", "address": "<地址>", "typecode": "<类型编码>", "photos": {"title": "<标题>", "url": "<图片 URL>"}}]}
```

**没有 `location` 字段**。搜索接口不能提供坐标，这是"每个 POI 必须查详情"的直接原因。`photos` 是服务端取 `photos[0]` 后的**单个对象**，可能缺席，不是数组。

### 4.3 `maps_text_search`

```json
{
  "suggestion": {"keywords": "<关键词>", "ciytes": [{"name": "<城市>"}]},
  "pois": [{"id": "<POI ID>", "name": "<名称>", "address": "<地址>", "typecode": "<类型编码>", "photos": {"title": "<标题>", "url": "<图片 URL>"}}]
}
```

- 同样**没有坐标**。
- `suggestion.ciytes` 是官方实现的拼写照原样，因 API 字段名是 `cities`，实际恒为 `[]`，不要用于城市判断。
- `types` 参数不会发送；需要类型约束就写进 `keywords`。

### 4.4 `maps_search_detail`

```json
{
  "id": "<POI ID>",
  "name": "<名称>",
  "location": "<lng>,<lat>",
  "address": "<地址>",
  "business_area": "<商圈或 []>",
  "city": "<cityname，可能为 []>",
  "type": "<类型>",
  "alias": "<别名或 []>",
  "photos": {"title": "<标题>", "url": "<图片 URL>"},
  "rating": "<或缺失>",
  "cost": "<或缺失>",
  "open_time": "<或缺失>"
}
```

- `location` 是**唯一可信坐标来源**。
- `city` 来自高德的 `cityname` 字段（不是 `city`）；**详情没有 `province`**，`city` 为空时只能用地址前缀判断城市。
- 详情里**没有 `typecode`**，只有 `type`；去重需要的 `typecode` 必须沿用搜索候选。
- `photos` 是服务端取 `photos[0]` 后的单个对象，可能缺席，不是数组。
- `biz_ext` 是对象展开、会**平铺到顶层**；但官方 0.0.8 的 `handleSearchDetail` **不发送 `extensions=all`**，而 `biz_ext` 只在 `extensions=all` 时返回 → 因此**不要假设**有 `rating`/`cost`/`open_time`。字段真的出现时才使用。
- 空字段常以 `[]`、`""` 或缺席出现，必须当作"未核实"，不能原样输出 `[]`。
- 详情缺 `id`（无法对应到请求 id）时视为不可信结果，必须拒绝，不能补一个 id。
- 无效 `id` 可能触发未捕获异常（`data.pois[0]` 为 undefined），返回 `isError: true` 且文本为 `Error: …`；按失败处理，别当成空结果。

### 4.5 `maps_direction_walking`

```json
{
  "route": {
    "origin": "<lng>,<lat>",
    "destination": "<lng>,<lat>",
    "paths": [
      {
        "distance": "<米，字符串>",
        "duration": "<秒，字符串>",
        "steps": [{"instruction": "<导航说明>", "road": "<道路>", "distance": "<米>", "orientation": "<方向>", "duration": "<秒>"}]
      }
    ]
  }
}
```

- 数值路径是 `route.paths[i]`，`route` 下**没有** `route.distance`；`paths` 是数组，需按 `SKILL.md` §4.4 选一条。
- 单位来自高德 v3 步行文档：`distance` 为**米**、`duration` 为**秒**。
- 两个值的 JSON 类型官方未声明（字符串/数字均可能）→ 解析必须两者都接受，`""`、`[]`、`null` 视为无效。
- `route.paths` 通常 1 条；多于 1 条按 `SKILL.md` §4.4 选一条，禁止混用。
- `steps` 只作明细，禁止求和替代 `paths[].distance`。

### 4.6 错误文本与重试分类

官方错误文本携带的是高德 `info` 名称（不是数字 infocode），常见分类：

| `info` | 含义 | 立即重试有用吗 |
| --- | --- | --- |
| `INVALID_USER_KEY` | key 不正确或过期 | 否（检查 `AMAP_MAPS_API_KEY`） |
| `DAILY_QUERY_OVER_LIMIT` | 日配额超限，次日 0:00 解封 | 否（当天） |
| `SERVICE_NOT_AVAILABLE` | 无权限或路径错误 | 否 |
| `INSUFFICIENT_ABROAD_PRIVILEGES` | 海外坐标但无海外权限 | 否 |
| `OUT_OF_SERVICE` | 规划点不在中国陆地范围 | 否 |
| `ILLEGAL_CONTENT` | 查询内容非法 | 否 |
| `ACCESS_TOO_FREQUENT` | 1 分钟访问量超限，下一分钟解封 | 需等待 ≥60 秒，不能立即连发 |
| `CUQPS_HAS_EXCEEDED_THE_LIMIT` | 接口 QPS 超限 | 退避后可成功 |
| `ABROAD_DAILY_QUERY_OVER_LIMIT` | 官方描述为 QPS 超限（名称含 DAILY，勿按日配额处理） | 退避后可成功 |
| `UNKNOWN_ERROR` | 未知错误 | 无官方依据；可尝试 1 次但不保证 |

`SKILL.md` §8 只对超时/网络/5xx/`UNKNOWN_ERROR` 做一次立即重试；限流类**不自动重试**（需 ≥60 秒冷却，交互中不等待），确定性错误不重试。分类必须按独立 `info` token 与独立 HTTP 状态码匹配，禁止 `500` 子串匹配。

## 5. 明确不能替代的工具

完整 12 个工具中，本 Skill 不使用下面这些，也不得用它们替代第 2 节的 5 个：

| 工具 | 为什么不能替代 |
| --- | --- |
| `maps_distance` | 距离测量，返回距离/耗时摘要，不是完整步行方案；且 `type=0` 是直线距离。 |
| `maps_direction_driving` / `maps_bicycling` | 驾车/骑行路线，距离与耗时不可用于步行判断。 |
| `maps_direction_transit_integrated` | 公交方案，与"步行可达"不是同一口径。 |
| `maps_regeocode` | 坐标 → 地址，用于展示可以，不能反过来当 POI 坐标来源。 |

## 6. 未采纳的字段与声明

以下内容**不在**本契约内，运行时也不得假设：

- `v3/place/around` 的 `radius` 官方默认值与上限：本轮**未取证**，不要写具体数字；只能确认 MCP 层默认 `"1000"`，以及本项目自设的 30000 米工程保护值。
- `level` 的完整枚举：本轮**未取证**，不要枚举取值。
- 步行 `distance`/`duration` 的 JSON 类型：本轮**未取证**，解析必须同时兼容字符串与数字。
- `citylimit`：官方 `inputSchema` 未声明；实现内部会解构该字段，不传时为 `"false"`。不要传、不要依赖。
- 分页参数（`page`、`offset`）：官方 `inputSchema` 未声明。
- POI 评分/价格/营业时间的固定存在性：本版本未请求 `extensions=all`，通常不返回；缺失即未核实。
- 任何"步行速度"常量：仅作为选搜索半径的经验值出现在 `SKILL.md` §5.1，不进入回答。

## 7. 来源

- npm 包元数据：`https://registry.npmjs.org/@amap/amap-maps-mcp-server/latest`
- 已发布实现（工具 schema 与响应映射）：`https://unpkg.com/@amap/amap-maps-mcp-server@0.0.8/build/index.js`
- 包 README（安装方式）：`https://unpkg.com/@amap/amap-maps-mcp-server@0.0.8/README.md`
- 高德步行路径规划（单位口径）：`https://lbs.amap.com/api/webservice/guide/api/direction`
- 高德错误码说明（`info` 含义）：`https://lbs.amap.com/api/webservice/guide/tools/info`
- 高德地理编码（`location` 坐标序、缺失值为 `[]`）：`https://lbs.amap.com/api/webservice/guide/api/georegeo`
- 高德 POI 搜索（`biz_ext` 需 `extensions=all`）：`https://lbs.amap.com/api/webservice/guide/api-advanced/search`