# 高德周边探索 Skill（OceanBase 2026 生态创新赛道）

`gaode-nearby-explorer`：给定城市、起点（`经度,纬度` 或可地理编码的地址）和自然语言偏好，调用高德地图 MCP Server 搜索周边 POI，逐个取得真实坐标与步行路线，最后按可核验数据推荐最多 3 个地点。

本目录是 2026 生态创新赛道「高德」方向的参赛 Skill。**不修改赛道其他目录**（`dify/`、`minimax/`、`qoder/`、`stepfun/`）。

## 1. 它做什么

- 起点解析：输入坐标只做校验；输入地址用 `maps_geo` 地理编码，并核对城市。
- 候选检索：`maps_around_search`（周边）优先；失败或为空时回退 `maps_text_search`（关键词）。
- 坐标核验：搜索接口**不返回坐标**，每个候选都必须调用 `maps_search_detail` 取 `location`。
- 步行核验：每个候选都必须调用 `maps_direction_walking`，用返回的**米/秒**判断是否超时或超距。
- 决策：H6 类型过滤 → 硬约束过滤 → 去重（含跨半径全局去重）→ 城市一致性 → 稳定排序（距离/耗时 → 类型精确度 → 评分 → 人均价格）→ 截断到 3 条。
- 输出：地址、坐标、步行距离与时间、推荐理由，并明确标注所有未核实项。

它**不做**：跨城行程、导航播报、实时营业状态、评分/价格推断、多站路线串联。

## 2. 目录结构

```
gaode/
├── SKILL.md                        # Skill 主体（frontmatter + 规则）
├── README.md                       # 本文件：安装、使用、测试、审核对照
├── references/
│   ├── amap-mcp-contract.md        # 真实工具契约、信封、错误码、未取证项
│   └── decision-policy.md          # 决策策略伪代码（与 tests/policy.py 对应）
├── examples/
│   └── mcp-config.json             # MCP 宿主配置示例（占位 Key）
└── tests/                          # 全部为离线模拟测试，无第三方依赖
    ├── official_contract.json      # 真实服务端 tools/list 完整 12 工具抓取（含 used_subset: 5）
    ├── fixtures.py                 # 合成测试数据（明确标注）
    ├── mock_amap_server.py         # stdio JSON-RPC 模拟服务端
    ├── mcp_client.py               # 测试用 MCP 客户端
    ├── policy.py                   # 规则参考实现
    ├── test_policy.py              # 解析/约束/排序/去重/城市/错误分类
    ├── test_scenarios.py           # 端到端场景（模拟服务端）
    ├── test_mock_protocol.py       # 信封与工具契约一致性
    └── test_skill_contract.py      # 文档静态检查（防回归）
```

## 3. 安装

### 3.1 准备高德 Key

1. 注册并登录高德开放平台：<https://lbs.amap.com/>
2. 控制台 → 应用管理 → 创建应用 → 添加 Key，服务平台选择 **Web 服务**。
3. 复制 Key。它只通过环境变量 `AMAP_MAPS_API_KEY` 注入，**不要**写进 Skill 或提交到仓库。

### 3.2 配置 MCP Server

官方包 `@amap/amap-maps-mcp-server`（本 Skill 的契约基线固定为 `0.0.8`）以 stdio 方式运行：

```json
{
  "mcpServers": {
    "amap-maps": {
      "command": "npx",
      "args": ["-y", "@amap/amap-maps-mcp-server@0.0.8"],
      "env": {
        "AMAP_MAPS_API_KEY": "<YOUR_AMAP_MAPS_API_KEY>"
      }
    }
  }
}
```

把这段合并进宿主的 MCP 配置（`examples/mcp-config.json` 是同一份模板），然后重启宿主。不同宿主的配置文件位置不同，以宿主文档为准；关键是 `command`/`args`/`env` 三项与上面一致。等价的启动命令行是 `npx -y @amap/amap-maps-mcp-server@0.0.8`（需已设置 `AMAP_MAPS_API_KEY`）。版本号必须保留：`npx -y` 不加版本会漂移到新的 `latest`，契约可能变化。

首次运行 `npx` 需要联网下载包；内网环境可先 `npm i -g @amap/amap-maps-mcp-server@0.0.8`，再把 `command` 改为 `mcp-amap`。

### 3.3 安装 Skill

把整个 `gaode/` 目录放到宿主的技能目录，并重命名为 `gaode-nearby-explorer`（与 `SKILL.md` frontmatter 的 `name` 一致）。`SKILL.md`、`references/`、`examples/` 要一起安装；`tests/` 只用于自测。

宿主加载后应能看到名为 `gaode-nearby-explorer` 的 Skill。

### 3.4 验证

1. 确认 MCP 连接成功：对服务端执行 `tools/list`，应返回完整 12 个工具；本 Skill 使用
   `maps_geo`、`maps_around_search`、`maps_text_search`、`maps_search_detail`、`maps_direction_walking` 这 5 个。
   若工具名或参数与 `references/amap-mcp-contract.md` 不一致，以宿主实际返回为准，并在回答中说明差异。
2. 用一个明确地址试跑（例如“北京 望京 附近的咖啡馆，步行 15 分钟内”），检查输出是否包含坐标与米/秒数据。
3. 若返回 `INVALID_USER_KEY`，检查 `AMAP_MAPS_API_KEY` 是否为 **Web 服务** 类型的 Key。

## 4. 输入约定

| 输入 | 说明 |
| --- | --- |
| 城市 | 中文城市名，用于城市一致性和关键词回退 |
| 起点 | `116.481488,39.990464`（`经度,纬度`）或可解析地址 |
| 关键词 | 如“咖啡馆”“公园”“便利店” |
| 时间上限 | 如“步行 15 分钟内”→ `max_walk_minutes=15` |
| 距离上限 | 如“1 公里内”→ `max_walk_meters=1000` |
| 偏好 | 如“评分高”“便宜”“近”→ 软偏好，只影响排序 |

**最多推荐 3 个**，用户要求更多也不扩。经纬度顺序固定为 `经度,纬度`；顺序颠倒或越界的输入直接拒绝，不做“自动修复”。

## 5. 测试

### 5.1 运行

```powershell
cd gaode/tests
python -m unittest discover -v
```

要求 Python 3.11+，**不需要** pytest 或任何第三方包。测试通过 `stdio` 启动 `mock_amap_server.py`，走真实 MCP JSON-RPC 报文格式（`initialize` → `tools/list` → `tools/call`）。

也可以用标准库 unittest 单独跑某一组：

```powershell
python -m unittest test_policy -v
python -m unittest test_scenarios -v
```

### 5.2 覆盖范围

| 文件 | 覆盖 |
| --- | --- |
| `test_policy.py` | 坐标解析/越界/负坐标/拒绝换序；米秒解析与非法值；多路径选择；起点回显校验；`biz_ext` 缺失与空值；详情无 province/缺 id；城市后缀与直辖市 `[]`；H6 类型约束；去重（id/名称/typecode/地址/字段合并）；默认多级排序与稳定全序；半径交集；错误分类 |
| `test_scenarios.py` | 正常路径（每候选都调详情+步行）；3 条上限；时间/距离边界；缺坐标/换序/跨城/重复候选；跨半径同名不同 ID 去重；咖啡馆查询排除加油站；瞬时重试；限流不重试；周边失败回退；起点地理编码；半径扩张；偏好排序 |
| `test_mock_protocol.py` | `initialize`/`tools/list` 与真实抓取的完整 12 工具一致；`used_subset` 为 5；成功信封与 photos 形态；错误信封（非 JSON）；未知工具/已声明未实现工具 |
| `test_skill_contract.py` | frontmatter、五工具名、无编造工具名、参数、坐标序、单位、3 条上限、硬/软约束、去重、城市、错误重试、第二轮整改要点、引用链接、无占位符/密钥 |

### 5.3 实际运行结果

**运行时间**：2026-10-30（Asia/Shanghai）
**环境**：Windows 11（10.0.22621），Python 3.13.3，无 pytest（仅标准库 unittest）
**命令**：`python -m unittest discover -v`（工作目录 `gaode/tests`）

| 模块 | 用例数 | 结果 |
| --- | --- | --- |
| `test_policy.py` | 54 | 全部通过 |
| `test_scenarios.py` | 27 | 全部通过 |
| `test_mock_protocol.py` | 9 | 全部通过 |
| `test_skill_contract.py` | 30 | 全部通过 |
| **合计** | **120** | **OK（0 失败，0 错误）** |

原始输出末尾：

```text
Ran 120 tests in 1.885s

OK
```

（以上为本次真实运行结果；完整日志保留在仓库外的临时目录，未做任何修饰。）

第二轮整改在原有 90 项测试基础上新增 30 项；原有用例没有删除，其中 2 项因真实 `maps_search_detail` 不返回 `province` 而改名并强化（见 §6.1 与整改报告）。

### 5.4 模拟 vs 真实（必读）

- **本仓库测试全部是模拟测试**：POI、坐标、路线、评分均为 `tests/fixtures.py` 中人工构造的数据，服务端是 `tests/mock_amap_server.py`。
- 真实高德环境只验证过两件事（2026-10-30，用无效 Key 的 stdio 探针）：
  1. 真实服务端 `tools/list` 返回的完整 12 个工具名与 `inputSchema`；
  2. 真实服务端在错误路径上的信封形态（`isError: true` + 非 JSON 文本，如 `Around Search failed: INVALID_USER_KEY`）。
- **没有**用真实 Key 跑通过任何搜索、详情或步行请求；**没有**真实 POI/坐标/距离数据——就数据而言，这些测试**不是真实高德**环境的验证；**没有**在真实 LLM 宿主里做端到端行为测试。
- 因此：模拟测试通过只证明“文档规则与参考实现一致”，**不能**证明真实高德环境下输出一定正确。

## 6. 第一轮审核问题对照

| 级别 | 问题 | 处理位置 |
| --- | --- | --- |
| P0 | 缺少真实工具名与参数契约 | `SKILL.md` §4.1；`references/amap-mcp-contract.md` §2（逐字 schema） |
| P0 | 坐标顺序不统一 | `SKILL.md` §4.2（`经度,纬度` 唯一口径、越界拒绝、不修复） |
| P0 | 搜索摘要被当作坐标来源 | `SKILL.md` §4.1/§5.2（每个候选必须详情）；契约文档注明搜索无 `location` |
| P0 | 米/秒与分钟混用 | `SKILL.md` §4.4（单位、字符串/数字解析、`>0`、多路径、回显校验） |
| P1 | 缺少 `maps_geo` 起点流程 | `SKILL.md` §3（坐标校验 / 地址地理编码 / 失败停止） |
| P1 | 多偏好排序不清 | `SKILL.md` §6.3（硬约束→软偏好字典序→缺数据最后→稳定全序） |
| P1 | 硬约束/软偏好/稳定排序未定义 | 同上；`references/decision-policy.md` §4–§6 |
| MEDIUM | 周边搜索失败无回退 | `SKILL.md` §5.2/§8（回退关键词并记录） |
| MEDIUM | 未检查 `isError`、无重试 | `SKILL.md` §4.3/§8（信封三查、瞬时重试 1 次、限流不自动重试、确定性不重试） |
| MEDIUM | `biz_ext` 处理错误 | `SKILL.md` §6.4（默认可能不返回、缺失即未核实、不推断） |
| MEDIUM | POI 重复 | `SKILL.md` §6.5（id + 归一化名称 + ≤50 米 + typecode 不冲突 + 跨半径去重） |
| MEDIUM | 不支持最大步行距离 | `SKILL.md` §2/§5.1/§6.2（`max_walk_meters`，边界含等号） |
| MEDIUM | 可能跨城推荐 | `SKILL.md` §6.6（城市自校验、`[]` 用地址前缀、未知标注；详情无 province） |
| — | 缺 README/安装/测试 | 本文件 §3–§5；`tests/` |

## 6.1 第二轮审核问题对照

| 级别 | 问题 | 处理位置 |
| --- | --- | --- |
| HIGH | 跨半径 accepted 去重缺陷 | `SKILL.md` §6.5；`policy.dedupe_candidates`；场景测试 `test_cross_radius_different_ids_same_name_near_are_deduped` |
| HIGH | H6 类型硬约束未真正生效 | `SKILL.md` §6.1；`policy.is_type_relevant`/`hard_constraints`；咖啡馆 vs 加油站反例测试 |
| HIGH | 默认多级排序缺失 | `SKILL.md` §6.2；`policy.DEFAULT_PREFS`；距离相同次级排序测试 |
| HIGH | 契约文件仅 5 工具、未区分完整/子集 | `tests/official_contract.json` 改为 `scope: full_tools_list`（12）+ `used_subset`（5）；README/契约文档/测试同步 |
| HIGH | 详情 province 依赖、fixtures 不真实、去重误删 | `SKILL.md` §6.6/§6.5；fixtures 去掉 province、photos 改对象；`same_place` 加 typecode 冲突与字段合并测试 |
| LOW | 负坐标、半径交集、限流规则、缺 id、photos、版本固定、`.gitkeep`、瞬态误判 | `policy.py`/`SKILL.md`/契约文档/fixtures；对应 `TestCoord`、`TestRadius`、`TestDetail`、`TestErrorClassification` |

## 7. 已知限制与未取证项

- `v3/place/around` 的 `radius` 官方默认值与上限**未取证**：`SKILL.md` 只确认 MCP 层默认 `"1000"`，30000 米是本项目自设的工程保护值，不是官方上限。
- `maps_geo` 的 `level` 完整枚举**未取证**：只按“含省/市/区县字样”做近似判断，不枚举取值。
- 步行 `distance`/`duration` 的 JSON 类型**未取证**：解析同时接受字符串与数字。
- 官方 MCP `0.0.8` 不请求 `extensions=all`，因此 `rating`/`cost`/`open_time` **通常不返回**；“评分高”类偏好多数情况下只能退化为按步行时间排序，并在输出中标注未核实。
- `maps_geo.city` 与 `maps_text_search.types` 在 `0.0.8` 中不会进入请求；城市与类型过滤由本 Skill 自行校验/写进关键词。
- H6 使用的类型同义词表（咖啡/餐厅/公园/酒店…）是**项目内的启发式规则**，不是高德官方 POI 分类枚举；未知类型词按"不淘汰"处理，宁可少过滤也不误杀。
- 默认排序中的"类型精确度"依赖上述启发式；评分/价格缺失时只排最后，不补 0 分/0 元，也不推断。
- 未在真实高德 Key、真实宿主、真实用户提问上做端到端验证。

## 8. 版本基线

| 组件 | 版本/口径 |
| --- | --- |
| MCP Server | `@amap/amap-maps-mcp-server@0.0.8` |
| MCP 协议 | `2024-11-05` |
| 工具集 | 完整 12 个（`tests/official_contract.json` 的 `scope: full_tools_list`）；本 Skill 使用 `used_subset` 中的 5 个 |
| 契约抓取 | 2026-10-30，`tests/official_contract.json`（完整 12 工具原始 schema） |
| 高德 Web 服务 | v3 文档口径（米/秒、`经度,纬度`、`info` 错误名） |

## 9. 凭据与安全

- Skill 内不写入任何 Key、Cookie 或令牌；Key 只从环境变量读取。
- 测试使用假 Key 的模拟服务端，不会发起真实请求。
- 输出中的每个坐标、距离、时间都必须来自本轮工具返回；失败调用不得伪装成成功或空结果。

## 10. 实测输出

```text
gaode\tests> python -m unittest discover -v
...
Ran 120 tests in 1.885s

OK
```

说明：这是模拟测试的完整结果；它证明 `SKILL.md` 的规则与 `tests/policy.py` 的参考实现一致，**不代表**已用真实高德 Key 验证过真实 POI 数据（见 §5.4）。