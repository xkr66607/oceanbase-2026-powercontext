# MiniMax SDD Context Module — M3 交付说明

本目录是 OceanBase 2026 大赛生态中 **MiniMax 赛道**的参赛实现：用 Scheme B
完成《规有所依——面向软件持续演进的 SDD 上下文管理系统》。

M2 的核心实现（SeekDB 检索、规格版本管理、PowerContext 状态持久化、MiniMax
实际改码成果、已通过的目标/回归测试）在 M3 中**冻结**。M3 只做交付加固：
一键脚本、可复核证据、复现文档、证据索引与从零复现。除 `minimax/` 外没有修改
其他赛道目录、PowerContext 源码或既有服务。

> **当前质量状态（M9，2026-10-31）：** M8 的两个 P2 已修复：真实 diff 使用
> `a/minimax/...` 实际仓库路径并在完整布局 copy 中完成正向/反向验证；artifact
> 测试改用真实 POST 内容作为独立基线并新增 `content_digest_matches_content`。
> A/B/C/D/E1/E2 均通过；真实 PowerContext live `verify_all` 为
> **36/36 checks、官方六项 6/6 PASS**。M7 的“E2 NOT VERIFIED / PARTIAL”是
> 历史状态，保留在 M7 报告中。入口见
> [M9 复核入口](evidence/M9_REVIEW_START_HERE.md)。

## 0. 状态标记与诚实边界

本文档对每个结论使用四类标记，不把“计划”写成“实测”：

| 标记 | 含义 |
|---|---|
| **已实测** | 本次会话中实际执行命令并观察到结果 |
| **已通过自动测试** | 由 `unittest` / `node --test` / `verify_all.py` 自动判定 |
| **已完成但未跨机器验证** | 代码/脚本已完成，在独立目录或单机验证过；没有 Docker 干净机器或第二台机器验证 |
| **已知限制** | 明确未覆盖或不能保证的事项 |

关键边界：

- **PowerContext 是外部服务**，M3 脚本不启动、不迁移、不重启它。没有可用的
  PowerContext 时，`verify-all.ps1` 会诚实返回 `PARTIAL`（exit 2），而不是伪造
  PASS。
- **SeekDB 是嵌入式单节点**，不是远程 OceanBase 集群。
- **红基线是历史证据**：当前 `metrics.mjs` 已由 MiniMax 实现 `forecastCost`，
  直接运行测试只会得到绿色；红基线来自改前会话记录，不能在不回退代码的情况下
  重放。
- **没有 Docker clean-machine 测试**：M3-E 是独立目录 + 新 venv + 新 SeekDB
  数据目录的本地干净副本，不是容器/干净虚拟机。

## 1. 背景与目标

官方任务要求一个能随软件规格持续演进、为编码 Agent 组装正确上下文的系统。传统
做法把规格、代码、测试、任务状态混在一个提示词里，规格更新后旧内容会污染新任务。
本项目拆成两个有明确边界的存储：

- **SeekDB**：版本化规格、规格 chunk、代码/测试证据、检索 trace；
- **PowerContext**：跨进程存活的任务状态（目标、已完成、待办、验证记录）；
- **Context Module**：解析/导入规格、解析版本、检索证据、恢复任务状态、组装
  `minimax-context-v1` 上下文；
- **MiniMax Code**：真正读取上下文、修改目标代码、运行测试的开发 Agent。

M3 的目标不是重写实现，而是让评委能独立完成：

```text
初始化 → 导入 v1 → 组装 v1 上下文 → 导入 v2 → 确认 v1 被 supersede
→ 组装 v2 上下文 → 保存/恢复 PowerContext 状态 → 目标+回归测试
→ 一键验证 → 安全重置
```

## 2. 架构与边界

```text
          specs / code / tests                         task state
                  │                                       │
                  ▼                                       ▼
      SeekDB（嵌入式工程证据）                 PowerContext（外部 HTTP 服务）
      • 规格版本 / chunk                        • Atomic Memory artifact
      • 代码 / 测试引用                         • scope / sequence
      • 向量 + 全文索引                         • 任务完成/待办/验证
                  │                                       │
                  └──────────────────┬────────────────────┘
                                     ▼
                        Context Module（本目录）
                        • SpecIngestionService
                        • ContextBuilder
                        • 版本选择 / 证据装配
                                     │
                    ┌────────────────┴────────────────┐
                    ▼                                 ▼
          CLI / HTTP demo（M3 包装）          MiniMax Code（真实改码）
```

**存储边界（已实测）**

- SeekDB 处理“工程事实”：规格、代码片段、测试片段、可追溯的检索结果。
- PowerContext 处理“任务事实”：上次做到哪里、下一步是什么、验证过什么。
- 两边都不是对方的缓存；不改写 PowerContext 的 SQLite 数据库，不把任务状态塞进
  SeekDB，也不把规格正文塞进 PowerContext。

## 3. 职责划分

| 组件 | 职责 | 不负责 |
|---|---|---|
| `context_module/core` | 领域模型、错误、端口 | 不实现具体存储 |
| `context_module/ingestion` | Markdown 规格解析、单调版本导入 | 不直接改数据库文件 |
| `context_module/retrieval` | 按 task + spec version 组装 bundle | 不启动外部服务 |
| `context_module/adapters/seekdb` | 真实嵌入式 SeekDB DDL/写入/向量检索/trace | 不做语义 embedding 服务 |
| `context_module/adapters/powercontext` | HTTP API、scope、Atomic Memory、prepare | 不管理 PowerContext 进程 |
| `scripts/demo_cli.py` | M3 一键本地编排 | 不重写核心逻辑 |
| `scripts/context_server.py` | 给 Context Module 加 HTTP demo 入口 | 不是生产网关 |
| `scripts/m3_powercontext_roundtrip.py` | 三进程状态保存/恢复验证 | 不启动 PowerContext |
| MiniMax Code | 真实编辑 `metrics.mjs`、跑测试 | 不改测试、不改规格 |

## 4. 目录结构

```text
minimax/
├── README.md
├── requirements.lock              # M3 固定依赖
├── pyproject.toml
├── .env.example
├── context_module/                # M2 冻结实现
│   ├── core/                      # models / errors / ports
│   ├── ingestion/                 # spec_parser / version service
│   ├── retrieval/                 # context_builder
│   ├── adapters/
│   │   ├── seekdb/                # real pylibseekdb adapter + in-memory
│   │   └── powercontext/          # real HTTP adapter + in-memory
│   └── api/                       # contract / endpoint table
├── specs/
│   ├── v1/forecast-cost.md
│   └── v2/forecast-cost.md
├── examples/target_project/       # Node target + red→green tests
├── tests/                          # unit / integration / acceptance
├── scripts/
│   ├── setup.ps1                   # M3 一键初始化
│   ├── run-demo.ps1                # M3 一键演示 + HTTP + 可选 PC
│   ├── verify-all.ps1              # M3 一键验证（0/2/1）
│   ├── reset-demo.ps1              # 安全重置
│   ├── demo_cli.py                 # init/context/upgrade/demo/status
│   ├── context_server.py           # stdlib HTTP demo
│   ├── m3_powercontext_roundtrip.py
│   ├── m2a_seekdb_ingest.py         # M2 历史脚本，保留
│   └── m2b_powercontext_roundtrip.py
└── evidence/
    ├── FINAL_EVIDENCE_INDEX.md
    ├── M3_EXECUTION_LOG.md
    ├── M3_COMPLETION_REPORT.md
    ├── M3_OFFICIAL_EVIDENCE_AUDIT.md
    ├── OFFICIAL_ACCEPTANCE_MATRIX.md
    ├── m3_repro/                    # M3-E 从零复现日志
    └── ...                          # M0/M1/M2 历史证据
```

`.venv/`、`.venv-seekdb/`、`.data/` 都是本地目录，已被 `.gitignore` 忽略；不会
把 token、venv、SeekDB 二进制数据提交。

## 5. 环境要求

| 项目 | 要求 | 本次实测 |
|---|---|---|
| 操作系统 | Windows 10/11（PowerShell 5.1+）；Linux 可手工执行 Python 命令 | Windows 11 `10.0.22621-SP0` |
| Python | **3.12** | 3.12.9 |
| Node.js | **≥ 20** | v24.15.0 |
| PowerShell | Windows PowerShell 5.1 或 PowerShell 7 | 5.1.22621 |
| 网络 | 首次安装依赖需要 PyPI；其余本地运行不需要网络 | 已实测 |
| Docker | **非必需**；本项目没有 Docker 编排 | 未使用 |
| PowerContext | **可选的外部服务**；仅第 14 节需要 | VM 上既有 `powercontext:1.4.0` |

## 6. 依赖版本

Python 依赖固定为：

```text
pylibseekdb==1.4.0.post2
PyMySQL==1.2.3
```

`requirements.lock` 是安装入口，`pyproject.toml` 的 `dependencies` 与之一致。
`pylibseekdb` 是嵌入式库，不是需要单独启动的数据库服务。`PyMySQL` 是
`pylibseekdb`/SeekDB 连接链路需要的 MySQL 协议客户端依赖。

Node 目标工程**没有 npm 依赖**，只用 Node 内置 `node:test`、`assert`；因此无需
`npm install`。不要为了“看起来完整”而添加不存在的 npm 依赖。

## 7. 初始化

在 `minimax/` 目录，用 Windows PowerShell：

```powershell
Set-Location .\minimax
.\scripts\setup.ps1
```

脚本会：

1. 检查 Python 3.12 和 Node ≥ 20；
2. 创建/复用 `.venv`；
3. 从 `requirements.lock` 安装固定版本；
4. `pip check`；
5. 初始化嵌入式 SeekDB 数据目录（默认 `.data/seekdb_m3`）；
6. 导入 v1 规格和工程证据（代码 + 两个测试文件）；
7. 输出 `SETUP PASS`，失败时非零退出。

**幂等性（已实测）**：重复执行不会删除已有 v1/v2 数据；若数据库已升级到 v2，
`init` 会保留当前 active 版本并返回 `skipped_higher_active_version`（`upgrade`
已到 v2 时返回 `kept_existing`）。若需要从零开始，先用第 17
节的重置脚本，或换一个 `-DbPath`。

常用参数：

```powershell
.\scripts\setup.ps1 -VenvDir .venv -DbPath .data\seekdb_m3
.\scripts\setup.ps1 -SkipInstall          # venv 已安装依赖时
.\scripts\setup.ps1 -Python C:\Python312\python.exe
```

## 8. 配置

复制 `.env.example` 为 `.env`（不要提交 `.env`），或直接设环境变量：

| 变量 | 默认 / 示例 | 说明 |
|---|---|---|
| `SEEKDB_PATH` | `./.data/seekdb_m3` | 嵌入式 SeekDB 数据目录，不是 URL |
| `POWERCONTEXT_BASE_URL` | `http://127.0.0.1:18000` | PowerContext HTTP 地址；必须是已运行服务 |
| `POWERCONTEXT_ACCESS_TOKEN` | 空 | Bearer token；从运行环境读取，写入仓库即泄密 |
| `CONTEXT_API_HOST` | `127.0.0.1` | M3 demo server 监听地址 |
| `CONTEXT_API_PORT` | `8765` | M3 demo server 端口 |
| `NODE_MIN_MAJOR` | `20` | 文档用最低 Node 主版本 |

**PowerContext 的真实依赖（已实测）**：本次验证使用既有
`powercontext:1.4.0` 容器，HTTP 端口 `18000`，后端为 SQLite；容器内 auth 为
`enforced`。该版本 `/health` 返回 **404**，不要把它当健康检查；可用 `/docs`
或 `/v1/capabilities` 确认服务存活。M3 未启动/停止/修改该容器，也未迁移其
SQLite 数据库。

## 9. 数据导入

`setup.ps1` 自动导入；也可单独执行：

```powershell
.\.venv\Scripts\python.exe -B scripts\demo_cli.py init --db .data\seekdb_m3
```

导入内容：

- `spec:forecast-cost` v1（`specs/v1/forecast-cost.md`）；
- 代码证据 `code:metrics`（当前 `examples/target_project/src/metrics.mjs`，已含
  `forecastCost`）；
- 目标测试 `test:forecast-cost`；
- 回归测试 `test:metrics-existing`。

工程证据带真实路径、行号、SHA256 前缀和 git commit（若可读）。实际数据落在
SeekDB 的 `mm_spec_sources / mm_spec_versions / mm_spec_chunks / mm_evidence /
mm_retrieval_trace` 表中，不是 JSON 假数据。

## 10. Context Module 入口

### 10.1 CLI（推荐先从这开始）

```powershell
# 查看当前 active 版本
.\.venv\Scripts\python.exe -B scripts\demo_cli.py status --db .data\seekdb_m3

# 组装 v1 / v2 上下文
.\.venv\Scripts\python.exe -B scripts\demo_cli.py context --db .data\seekdb_m3 --spec-version 1 --full-out .data\v1-context.json
.\.venv\Scripts\python.exe -B scripts\demo_cli.py context --db .data\seekdb_m3 --spec-version 2 --full-out .data\v2-context.json

# 一次完成 v1 -> v2 本地序列
.\.venv\Scripts\python.exe -B scripts\demo_cli.py demo --db .data\seekdb_m3 --json-out evidence\m3_demo_run.json
```

`context` 默认使用进程内 task state，是为了让本地演示不依赖外部服务；这**不是**
“PowerContext 已替代”。真实跨进程状态复用见第 14 节。

### 10.2 HTTP demo server

```powershell
.\.venv\Scripts\python.exe -B scripts\context_server.py --db .data\seekdb_m3 --port 8765 --state memory
```

端点：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 返回 `status: ok`、active 版本、存储边界 |
| GET | `/api/status` | SeekDB 版本/chunk/trace 计数 |
| POST | `/api/context` | 组装上下文；`task_id/task/spec_source_id/spec_version` |
| POST | `/api/ingest` | 导入一个工作区内的 `.md` 规格 |

`--state powercontext` 可把 task state 换成真实 PowerContext adapter；此时必须提供
`POWERCONTEXT_BASE_URL`、`POWERCONTEXT_ACCESS_TOKEN` 和 `--scope-id`。服务本身仍需
外部启动。

## 11. 输入与输出结构

### 11.1 `/api/context` 请求

```json
{
  "task_id": "m3-demo-task-001",
  "task": "Implement forecastCost for planned calls",
  "spec_source_id": "spec:forecast-cost",
  "spec_version": 2
}
```

- `task_id`：任务标识；PowerContext 模式用它定位 artifact。
- `task`：当前任务描述，进入上下文。
- `spec_source_id`：规格源，默认 `spec:forecast-cost`。
- `spec_version`：显式选择版本；不传时用 active 版本。显式 v1 仍可审计，但不会把
  v1 当作 active。

### 11.2 `/api/context` 响应（`minimax-context-v1`）

关键字段：

```json
{
  "contract_version": "minimax-context-v1",
  "task_id": "m3-demo-task-001",
  "spec_source_id": "spec:forecast-cost",
  "spec_version": 2,
  "specs": [{"path": ".../specs/v2/forecast-cost.md", "excerpt": "..."}],
  "code": [{"path": "examples/target_project/src/metrics.mjs", "excerpt": "..."}],
  "tests": [
    {"path": "examples/target_project/tests/forecast-cost.test.mjs"},
    {"path": "examples/target_project/tests/metrics.test.mjs"}
  ],
  "completed": ["..."],
  "todo": ["..."],
  "verification": [{"name": "...", "status": "PASS"}],
  "trace": {
    "task_state_loaded": true,
    "requested_spec_version": 2,
    "active_spec_version": 2,
    "code_candidates": 1,
    "test_candidates": 2,
    "boundary": "SeekDB=spec/code/test evidence; PowerContext=task state"
  }
}
```

`trace.boundary` 是刻意的可审计标记：上下文里哪个部分来自 SeekDB、哪个部分来自
PowerContext，必须可区分。不得把 PowerContext 的任务状态说成 SeekDB 检索结果。

## 12. 完整验证样例

以下为 M3 实际跑通的样例（数值来自 `evidence/m3_repro/`）：

```powershell
Set-Location .\minimax
.\scripts\setup.ps1
.\scripts\run-demo.ps1
.\scripts\verify-all.ps1
```

预期关键输出：

```text
SETUP PASS
[PASS] Context Module HTTP: v2 + code + tests
DEMO PASS
```

`run-demo.ps1` 会：

1. `init`：v1 active，工程证据 3 条；
2. `demo`：v1 上下文 → 导入 v2 → v1 `superseded` → v2 上下文；
3. 启动 `context_server.py`，调用 `/api/health` 和 `/api/context`，确认
   `spec_version=2`、code/test 非空；
4. 写 `evidence/m3_demo_run.json`、`evidence/m3_demo_server.json`；
5. 可选 `-WithPowerContext`：执行三进程 PowerContext 往返（第 14 节）。

实际 v2 检索距离示例：`0.487053 / 0.501316 / 0.508576`；v2 查询只返回 v2
chunk。完整 JSON 见 `evidence/m3_demo_run.json` 与
`evidence/m3_repro/m3_demo_run.json`。

### 12.1 一键完整验证

```powershell
# 不要求 PowerContext：缺失时返回 PARTIAL / exit 2
.\scripts\verify-all.ps1

# 要求 PowerContext（先按第 14 节设置环境变量）
.\scripts\verify-all.ps1 -RequirePowerContext
```

`verify_all.py` 在 M3 最终树实际执行 35 项检查，并生成六项矩阵（从零副本的旧版
脚本为 34 项；最终树多了一项“从零复现结果一致性”检查）。M5 新增
`evidence/minimax-tool-calls` 严格计数检查后共 36 项（有 PowerContext 时；无 token
时 PowerContext 项为 `NOT VERIFIED`）：

- Python 3.12 / Node 版本 / 依赖导入 / `pip check`；
- 证据文件、MiniMax session/model、代码/测试/规格哈希、红绿记录、测试完整性；
- 新 SeekDB 数据目录中的 v1→v2、v2-only 检索、真实 `COSINE_DISTANCE`、上下文；
- Python 66 tests（历史 39 + M7 新增 21 + M9 新增 6）、Node 10/6/4、静态扫描、语法/编译、UTF-8；
- 可选 PowerContext 三进程往返；
- 汇总为 `PASS / PARTIAL / FAIL / NOT VERIFIED` 六项。

结果写入 `evidence/m3_acceptance_result.json`。**exit code**：`0=PASS`，
`2=PARTIAL`（通常是外部 PowerContext 未配置），`1=FAIL`。没有通过
`skip`/删除断言/改预期来变绿。

## 13. v1 → v2 操作

```powershell
# 初始 v1（setup 已做）
.\.venv\Scripts\python.exe -B scripts\demo_cli.py init --db .data\seekdb_m3

# 先看 v1 上下文
.\.venv\Scripts\python.exe -B scripts\demo_cli.py context --db .data\seekdb_m3 --spec-version 1

# 升级到 v2
.\.venv\Scripts\python.exe -B scripts\demo_cli.py upgrade --db .data\seekdb_m3

# 再看 v2 上下文；v1 仍可审计但不是 active
.\.venv\Scripts\python.exe -B scripts\demo_cli.py context --db .data\seekdb_m3 --spec-version 2
```

实现行为（M2 冻结逻辑）：

- `SpecIngestionService` 拒绝 `version <= active.version`，不会静默覆盖；
- v1 行标记 `superseded`，v2 标记 `active`；
- 检索 SQL 按 `version` 精确过滤（v2 查询不返回 v1）；
- 规格正文 `content_hash` 是去掉 front matter 后正文的 SHA-256；文件级 SHA256
  是另一个口径，不能混用；
- `upgrade` 幂等：active 已是 v2 时返回 `kept_existing`，不重复插入。

## 14. PowerContext 保存与恢复

PowerContext 是**外部 HTTP 服务**，不是本地 SQLite 文件，也不是 SeekDB 的一部分。
M3 使用既有 `powercontext:1.4.0` API：

```powershell
$env:POWERCONTEXT_BASE_URL = "http://127.0.0.1:18000"   # 按实际服务地址
$env:POWERCONTEXT_ACCESS_TOKEN = "<从运行环境读取，勿写入仓库>"

.\.venv\Scripts\python.exe -B scripts\m3_powercontext_roundtrip.py init
.\.venv\Scripts\python.exe -B scripts\m3_powercontext_roundtrip.py resume
.\.venv\Scripts\python.exe -B scripts\m3_powercontext_roundtrip.py verify
```

三个命令是**三个独立 Python 进程**，不是同一进程里的对象复用：

1. `init`：创建新 scope，写入 `m3-task-001` 的 Atomic Memory artifact，并立即
   `GET` 回读，记录真实 `artifact_id`、`revision`、`content.text` 与
   `content_digest`；
2. `resume`：新进程调用 `GET /v1/atomic-memory/list` / `load` 恢复 prior state，
   逐字段比对 task-001 的期望状态，构造 `m3-task-002`，调用
   `/v1/context/prepare`，再保存第二个 artifact 并回读；
3. `verify`：第三个进程重新加载第二个任务，`GET` artifact，逐项比对身份字段、
   完整内容、摘要、task state（completed/todo/verification 等）和
   `context_snapshot`，再做 `prepare`；M5 脚本共有 12 项结构化断言。

> **历史口径：** 上面的 M3 证据是旧版脚本产生的 8 个断言（其中
> `artifact_get_matches` 只检查 id 非空、completed/todo/verification 只做子串/
> 名称匹配）。这些原始 8/8 结果保留为历史记录，但不能当作 M5 严格断言的执行
> 结果；M5 因当前环境缺少 PowerContext token 没有重跑，已在
> `M5_TEST_MATRIX.md` 标为 `NOT VERIFIED`。

本次 M3 历史实测（新 scope，非 M2 的旧 artifact；旧脚本 8 个弱断言）：

```text
scope: scp_245h3ynqgtc8cv5przp3pt7rnm
task-001 artifact: art_87e618efa5bc45a39fdf516a62bf133f
task-002 artifact: art_aede4750425f4b088c2ebe817cbf9438
历史断言: second_task_loaded / artifact_get_matches / completed_preserved /
          todo_preserved / verification_preserved / context_ready /
          context_contains_task_one / context_contains_task_two = 8/8 true
```

M5 的严格脚本不能沿用这 8 个弱断言：它会验证真实 `GET` 的 artifact id /
scope / revision / 完整 `content.text` / `content_digest`，并对完整 task state
逐字段比较；没有执行就没有资格写 PASS。

证据：`evidence/m3_powercontext/m3_pc_*.json`；从零副本的新 scope 证据：
`evidence/m3_repro/powercontext/`（`scp_1fgn1dr4nfa5xn353j3zw1fn9t`）。

`run-demo.ps1 -WithPowerContext` 会自动跑这三步；如果服务不可达或 token 缺失，
脚本会失败，而不是假装 PASS。`verify-all.ps1` 不带该要求时，会明确显示
`NOT VERIFIED` 并返回 `PARTIAL`。

## 15. MiniMax 实际改码过程

> 这是 **M2-C 历史事实**，不是 M3 重新让某个模型改码。M3 只核验并归档。

- 会话：`mvs_2dca9aea83b6443cb0c3a8d72f2253ab`
- 模型：`MiniMax-M3.1-Flash`；provider `minimax`；API `anthropic-messages`
- 会话时间：2026-10-31 12:32:30（Asia/Shanghai）开始
- 任务：`src/metrics.mjs` 实现 `forecastCost`；禁止改测试、规格、Context Module
- 原生工具：`read`、`edit`、`bash`、`write`、`glob`（不是通过 DeepSeek 代写）
- 工具计数（按原始 `messages.jsonl` 重算）：18 个含 `toolCall` 的 assistant 轮次 /
  25 个 toolCall parts（`bash` 15、`read` 5、`edit` 3、`glob` 1、`write` 1）；
  其中目标代码 `edit` 2 次、临时 `_spec_spotcheck.mjs` `edit` 1 次，另有 1 次
  `write` 写同一临时脚本。临时文件已被 MiniMax 删除，不属于目标代码改动。

实际轨迹：

| 时间 | 动作 | 结果 |
|---|---|---|
| 12:32:30 | `read` 附件 | 读取完整任务 |
| 12:32:33 | `read` ×3 | 读取 `metrics.mjs`、两个测试文件 |
| 12:34:25–26 | `bash` | 复现红基线：`tests 10 / pass 4 / fail 6 / exit 1` |
| 12:34:29 | `edit` | 抽取 `usableUsage` / `rowCost` / `roundMoney` |
| 12:34:34 | `edit` | 新增并导出 `forecastCost` |
| 12:34:36 | `bash` | `node --test`：`10/10 pass`，exit 0 |
| 12:35:40 | `bash` + 文本 | 最终全绿，报告只改了 `src/metrics.mjs` |

唯一的目标代码改动：

```text
minimax/examples/target_project/src/metrics.mjs
before SHA256 23FA4A7E007630A597A099827FCF51BED54C8C4395928FC9B4C228AD732584F9 (7303 bytes)
after  SHA256 cfe12e3a4745165a191bca54c5dd98da6f711956a92ac721fb5a3fe8adab8c8d (10873 bytes)
```

6 个目标测试与 4 个回归测试的哈希在改前/改后一致：
`094cc34a…` / `910f6ed7…`。证据：
`evidence/M2_MINIMAX_CODE_SESSION.md`、`evidence/minimax_session/messages.jsonl`、
`evidence/m2c_metrics.diff`、`evidence/m2c_test_integrity.json`。

**归属结论：** MiniMax 会话中的 `edit` toolCall 和 toolResult 是实际修改来源；
DeepSeek 侧只做只读检查、哈希、测试与文档。没有把 DeepSeek 的工作写成 MiniMax
的工作。

## 16. 测试命令与预期结果

> 本机实际 venv 目录是 `.venv-seekdb`；下面历史示例若写 `.venv`，请按当前环境
> 替换为 `.venv-seekdb`。M5 复审命令统一使用 `.venv-seekdb`。

在 `minimax/`：

```powershell
# Python 单元 + 集成 + 契约测试（内存适配器层 + E1 三进程）
.\.venv-seekdb\Scripts\python.exe -B -m unittest discover -s tests -t . -v
# M9 预期：Ran 66 tests ... OK, exit 0
# （历史 39 项 + M7 新增 21 项 + M9 新增 6 项：独立 artifact 基线及 a–e 负向/正向测试）
# 注意：E1 使用 mock HTTP；E2 的真实服务证据在 evidence/m9_e2_three_process.json
# 与 evidence/m9_acceptance_live_result.json，不能由 E1 推断通过。

# Node：目标 6 + 回归 4 + 全量 10
Set-Location .\examples\target_project
node --test tests\forecast-cost.test.mjs     # 6 pass, exit 0
node --test tests\metrics.test.mjs           # 4 pass, exit 0
node --test                                  # 10 pass, exit 0
Set-Location ..\..
```

**测试层级校准（M7）：**

| 层 | 内容 | 是否真实数据库/服务 |
|---|---|---|
| A | Python `unittest`（内存 `InMemorySpecStore` / `InMemoryTaskStateStore`） | 否；只验证内存适配器与契约 |
| B | Node 目标测试 `forecast-cost.test.mjs` | 否；验证 `src/metrics.mjs` 功能 |
| C | Node 回归测试 `metrics.test.mjs` | 否；验证既有行为 |
| D | SeekDB 真实嵌入式库：`setup/demo` 序列、`seekdb/*` 检查 | 是，真实 `pylibseekdb` 文件库 |
| E1 | mock HTTP + 三个独立 OS 进程：`m7_e1_three_process.py` | 否；只验证协议/CLI/进程边界 |
| E2 | 真实 PowerContext HTTP + 三进程：`m3_powercontext_roundtrip.py` | 是；M9 已在真实服务上完成 VM 与 Windows 两种三进程验证，**PASS**（M7 历史状态为 NOT VERIFIED） |

E1 通过不等于 E2 通过；真实 E2 必须单独报告，不能用 mock 的 3 个 PID 代替。

一键：

```powershell
.\scripts\verify-all.ps1 -RequirePowerContext
# M9 真实服务实测：36/36 checks、OVERALL=PASS、6/6（m9_acceptance_live_result.json）
# 无 token 时：PARTIAL/exit 2（m9_acceptance_result.json，环境边界，不是 E2 失败）
```

**不要**通过 `test.skip`、`test.only`、删除断言、修改预期结果、伪造环境变量或
跳过测试来获得绿色。`verify_all.py` 会扫描这些模式并拒绝弱断言。

## 17. 重置

只删演示数据，不动证据/源码/规格/M2 数据：

```powershell
.\scripts\reset-demo.ps1 -Force
```

默认只允许：

- `.data/seekdb_m3`（演示 SeekDB 目录）
- `.data/m3_powercontext.json`（演示用 scope 状态文件）

脚本会拒绝 `.data` 之外的路径、拒绝 `.data` 根本身、拒绝删除
`evidence/`、`specs/`、`context_module/`。删除前会打印目标；不带 `-Force` 时会
要求确认。**不会删除历史证据**，也不会删除 M2 的 `.data/seekdb_m2`。

## 18. 故障排查

| 现象 | 原因 | 处理 |
|---|---|---|
| `Python 3.12 not found` | PATH 中没有 3.12 | 传 `-Python C:\...\Python312\python.exe` |
| `venv must use Python 3.12` | 复用了旧 venv | 用新的 `-VenvDir`，或删除演示 venv 后重跑（不要删证据） |
| `pip install` 失败 | 无网络/索引不可达 | 联网后重跑；不要改 requirements 版本掩盖 |
| `pylibseekdb` 导入失败 | 平台 wheel 缺失/装错 venv | 确认 `-VenvDir` 对应 Python 3.12；重装 `requirements.lock` |
| SeekDB 初始化失败/锁 | 上一个进程未退出或目录被占用 | 关闭残留 Python/Context server；换 `-DbPath`；不要手工改 DB 文件 |
| `Context Module did not become healthy` | 端口占用/启动异常 | 换 `-Port`；查看 `evidence/m3_server_stderr.log` |
| `POWERCONTEXT_ACCESS_TOKEN is required` | 未设 token | 从运行环境注入；不要把 token 写入仓库 |
| PowerContext 401/403 | token 或地址错误 | 确认服务地址和 token 来自同一部署 |
| `/health` 404 | 该 PowerContext 版本没有 `/health` | 用 `/docs` 或 `/v1/capabilities` 做存活检查 |
| `verify-all` 返回 2 | 外部 PowerContext 未配置 | 设置环境变量并加 `-RequirePowerContext`；本地部分仍会显示 PASS |
| `verify-all` 返回 1 | 真实断言失败 | 看 `[FAIL]` 行和 `evidence/m3_acceptance_result.json`；不要 skip |
| PowerShell 禁止运行脚本 | 执行策略 | `powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1` |

## 19. 已知限制

- **没有 Docker clean-machine 验证**：M3-E 是独立本地目录 + 新 venv + 新
  SeekDB；未在真正干净 VM/容器中复现，不能宣称“任意机器一键必成”。
- **PowerContext 是外部依赖**：本项目不提供其安装包/容器编排；没有运行中的
  PowerContext 时，状态复用只能到 `NOT VERIFIED`。
- **SeekDB 嵌入式单节点**：没有集群、高可用、备份恢复、并发压测。
- **Embedding 是确定性特征哈希**，不是语义模型；检索结果只证明链路正确，不证明
  语义排序最优。
- **红基线是历史证据**：当前代码已实现，不能在不回退 `metrics.mjs` 的情况下重放
  红基线；M3 没有为了演示而回退核心成果。
- **MiniMax 会话不可自动重放**：归档的 45 条消息、toolCall、diff 和哈希可核验，
  但无法保证未来模型逐字复现同一编辑。
- **HTTP server 是 demo**：stdlib、单进程、无生产鉴权/限流/TLS；不是生产网关。
- **Windows 优先**：一键 `.ps1` 在 Windows PowerShell 5.1 实测；Linux 需按
  README 的 Python 命令手工执行。
- **未做 Git 收尾**：M3 不 commit/push/merge/tag/提交平台；等待用户授权。

## 20. 证据与文档索引

- [最终证据索引](evidence/FINAL_EVIDENCE_INDEX.md)
- [M9 复核入口](evidence/M9_REVIEW_START_HERE.md)
- [M9 完成报告](evidence/M9_COMPLETION_REPORT.md)
- [M9 测试矩阵](evidence/M9_TEST_MATRIX.md)
- [M9 执行日志](evidence/M9_EXECUTION_LOG.md)
- [M7 复审入口](evidence/M7_REVIEW_START_HERE.md)
- [M7 完成报告](evidence/M7_COMPLETION_REPORT.md)
- [M7 测试矩阵](evidence/M7_TEST_MATRIX.md)
- [M7 执行日志](evidence/M7_EXECUTION_LOG.md)
- [M5 复审入口](evidence/M5_REVIEW_START_HERE.md)
- [M5 完成报告](evidence/M5_COMPLETION_REPORT.md)
- [M5 测试矩阵](evidence/M5_TEST_MATRIX.md)
- [M5 执行日志](evidence/M5_EXECUTION_LOG.md)
- [M3 执行日志](evidence/M3_EXECUTION_LOG.md)
- [M3 完成报告](evidence/M3_COMPLETION_REPORT.md)
- [M3 官方六项证据复核](evidence/M3_OFFICIAL_EVIDENCE_AUDIT.md)
- [官方验收矩阵（M2 + M3 复核）](evidence/OFFICIAL_ACCEPTANCE_MATRIX.md)
- [M3 从零复现日志](evidence/m3_repro/)
- [M2 完成报告](evidence/M2_COMPLETION_REPORT.md)
- [M2 SeekDB 证据](evidence/M2_SEEKDB_EVIDENCE.md)
- [M2 PowerContext 证据](evidence/M2_POWERCONTEXT_EVIDENCE.md)
- [M2 MiniMax 会话](evidence/M2_MINIMAX_CODE_SESSION.md)
- [M1 完成报告](evidence/M1_COMPLETION_REPORT.md)

## 21. 范围声明

- M3 只修改 `minimax/` 内的文档、脚本、配置示例和证据；M2 核心实现、规格、测试、
  MiniMax 改码成果没有重写。
- M5 只修复 `minimax/scripts`、`minimax/tests` 和 `minimax/evidence` 中的证据检查、
  测试和报告；未修改目标源码、冻结测试、规格、历史证据或 PowerContext 服务源码。
  M5 中 `git apply` 空检查与 state 自比较的旧表述已由 M7 在原位加
  **[M7 更正]** 标注，历史记录未删除。
- M7 只修复质量证据和测试：真实补丁往返、state/artifact 独立测试、E1 三进程、
  M5 错误表述；未修改 M2 核心实现、目标源码、冻结测试、规格或 PowerContext
  服务源码。M7 的整体状态仍是 `PARTIAL`，E2（真实 PowerContext）为
  **NOT VERIFIED**；这是 M7 的历史结论。
- M9 只修复 M8 的两个 P2（真实仓库路径 diff、artifact 独立内容/digest 基线），
  并补做真实 E2；新增 `m9_*` 证据和 `M9_*.md` 四份文档。M9 不修改目标源码、
  冻结测试、规格、历史 diff 或 M4/M6/M8 报告。M9 最终 live 状态为
  **PASS / 6 项全 PASS**；M7/M8 的 PARTIAL 记录作为历史保留，不删除。
- 未修改 `qoder/`、`gaode/`、`dify/`、`stepfun/` 或其他赛道目录。
- 未修改 PowerContext 源码/容器/SQLite 数据库；只通过其公开 HTTP API 创建新
  scope 和 artifact。
- 未执行 `git commit / push / merge / rebase / tag`，未提交比赛平台。
- 任何“环境可复现”的结论都以第 19 节边界为准，不夸大。