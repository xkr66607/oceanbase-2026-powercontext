# M2-B — PowerContext 空状态、重启恢复与状态复用证据

- **阶段状态：PASS**
- 运行日期：2026-10-31（Asia/Shanghai）
- PowerContext 版本：`1.4.0`
- API 文档核实：`GET /docs` 公开 HTML 中内嵌 **OpenAPI 3.0.3**，共 **116 paths**；`/openapi.json`、`/redoc`、`/health` 需要认证。实际依据保存为 [powercontext_docs.html](powercontext_docs.html) 与 [powercontext_openapi.json](powercontext_openapi.json)。
- Scope：`scp_1bhyqzd28b9hj8ba7tn400ek4a`
- 机器可读证据：
  - [m2b_init.json](m2b_init.json)
  - [m2b_resume.json](m2b_resume.json)
  - [m2b_verify.json](m2b_verify.json)

## 1. 接口核实（没有猜测 API 路径）

在写入任何状态之前，先通过 PowerContext 自身的 `/docs` 核实了 OpenAPI 文档。实际使用的端点：

| 用途 | 方法 + 路径 | OpenAPI 中的位置 | 实际结果 |
|---|---|---|---|
| 建 scope | `POST /v1/scopes` | `/v1/scopes` | 201 |
| 读空状态 | `POST /v1/atomic-memory/list` | `/v1/atomic-memory/list` | 200，`items: []` |
| 写任务状态 | `POST /v1/scopes/{scope_id}/artifacts` | `/v1/scopes/{scope_id}/artifacts` | 201 |
| 单条读回 | `GET /v1/scopes/{scope_id}/artifacts/atomic-memory/{artifact_id}` | 同名 GET | 200 |
| 组装历史上下文 | `POST /v1/context/prepare` | `/v1/context/prepare` | 200，`status: ready` |

### 1.1 一个真实的兼容性发现

最初按旧版 `family: "memory"` 写入，PowerContext 返回 **HTTP 422**：

```json
{
  "error": {
    "code": "legacy_memory_operation_unsupported",
    "message": "...",
    "alternatives": [
      "POST /v1/scopes/{scope_id}/artifacts",
      "POST /v1/atomic-memory/list"
    ]
  }
}
```

这不是猜测出来的结果，而是实际请求的响应。因此 M2-B 改用官方 **Atomic Memory** 路径：

```json
{
  "family": "atomic-memory",
  "content": {
    "schema": "powercontext.atomic-memory.v1",
    "kind": "minimax.task-state.v1",
    "text": "<task-state JSON, <= 8192 bytes>"
  }
}
```

任务状态不是塞进 PowerContext 现有 SQLite，也没有改造其数据库；它是通过官方 artifact API 写入的。

## 2. 三次独立进程（重启边界）

M2-B 把“上下文模块重启”落实为**三个独立 Python 进程**，每个进程都有独立 PID；任务状态由 PowerContext API 读回，而不是从本地进程内存或本地 JSON 读取。

| 阶段 | 开始时间 (UTC) | PID | 动作 | 结果 |
|---|---|---:|---|---|
| `init` | `2026-10-31T04:22:52+00:00` | 36168 | 建 scope；确认空状态；写 `m2-b-task-001` | artifact `art_6ce6185ed51145bfb44d9150c23a4f83`，状态 `sequence` 1 |
| `resume` | `2026-10-31T04:22:53+00:00` | 31988 | **新进程**加载 `m2-b-task-001`；构造下一次任务输入；调用 `context/prepare`；写 `m2-b-task-002` | 读回 `art_6ce...`；新 artifact `art_f14454c08b984feeb05469900ad7243c`，状态 `sequence` 1 |
| `verify` | `2026-10-31T04:22:53+00:00` | 26724 | **再次新进程**加载 `m2-b-task-002`；`GET` 单条 artifact；再次 `context/prepare` | 状态、completed、todos、verification 全部保留；第二次 prepare 包含 `m2-b-task-002` |

这里的 `.data/m2b_powercontext.json` 只保存 scope/artifact 指针等本地运行信息；实际 `TaskState` 的 `completed`、`todos`、`verification` 均通过 PowerContext API 读回。`resume` 与 `verify` 都不是复用 `init` 的进程。

## 3. 空状态与首次写入

### 3.1 建 scope

实际请求：

```http
POST /v1/scopes
Authorization: Bearer <redacted>
Content-Type: application/json

{
  "idempotency_key": "minimax-m2b-scope-2026-10-31T04:22:52+00:00",
  "title": "MiniMax M2-B live task state",
  "summary": "Independent PowerContext scope for the M2-B restart/reload/use acceptance test. SeekDB owns specs; PowerContext owns task state."
}
```

实际响应（201）：

```json
{
  "scope_id": "scp_1bhyqzd28b9hj8ba7tn400ek4a",
  "title": "MiniMax M2-B live task state",
  "summary": "Independent PowerContext scope for the M2-B restart/reload/use acceptance test. SeekDB owns specs; PowerContext owns task state.",
  "parent_scope_id": null,
  "context_references": [],
  "external_references": [],
  "version": 1
}
```

请求 ID：`e973705323bd4844`。

### 3.2 空状态

`POST /v1/atomic-memory/list` 实际请求 body：

```json
{
  "scope_id": "scp_1bhyqzd28b9hj8ba7tn400ek4a",
  "kind": "minimax.task-state.v1",
  "limit": 100
}
```

实际响应（200）：

```json
{
  "items": [],
  "next_cursor": null
}
```

请求 ID：`359e91c330bf2ad1`（`db8af3ec89b16329` 为同一空状态检查的第二次调用）。`empty_before_write = []`。

### 3.3 写 `m2-b-task-001`

实际请求（artifact）：

```http
POST /v1/scopes/scp_1bhyqzd28b9hj8ba7tn400ek4a/artifacts
Content-Type: application/json

{
  "family": "atomic-memory",
  "content": {
    "schema": "powercontext.atomic-memory.v1",
    "kind": "minimax.task-state.v1",
    "text": "{\"schema\":\"minimax.task-state.v1\",\"task_id\":\"m2-b-task-001\",...}"
  }
}
```

实际响应（201）：

- `artifact_id = art_6ce6185ed51145bfb44d9150c23a4f83`
- `revision = 1`
- `sources = [{"source_type":"content","source_id":"src_d27f438ceecc459e88243aa427991e45"}]`
- `ETag = "revision:1"`（响应头）
- 请求 ID：`e3080d0acd100e2c`
- 响应字节数：`240`

`sequence = 1` 在写入的 `TaskState` 文本里，不在响应的顶层 JSON；不要把状态字段误读成 API 响应字段。

写入的状态内容：

```json
{
  "schema": "minimax.task-state.v1",
  "task_id": "m2-b-task-001",
  "objective": "Prove PowerContext task state survives a context-module restart and is used by the next task",
  "status": "in_progress",
  "spec_source_id": "spec:forecast-cost",
  "spec_version": 2,
  "completed": [
    "environment checked: local Windows + isolated pylibseekdb",
    "SeekDB v1 imported and v2 transactionally activated"
  ],
  "todos": [
    "restart the context module process",
    "reload task state through the PowerContext API",
    "inject the reloaded state into the next task context"
  ],
  "verification": [
    {
      "name": "seekdb-active-version",
      "status": "PASS",
      "command": "m2a_seekdb_ingest.py --reset",
      "output_excerpt": "active_version=2; returned_versions=[2]",
      "recorded_at": "2026-10-31T04:22:52+00:00"
    }
  ]
}
```

## 4. 重启后加载并实际使用（`resume`，PID 31988）

### 4.1 读回状态

`POST /v1/atomic-memory/list` 响应 200，`response_bytes = 1240`，请求 ID `0384bab6b981e33c`。读回内容：

- `task_id = m2-b-task-001`
- `artifact_id = art_6ce6185ed51145bfb44d9150c23a4f83`
- `completed` 2 项、`todos` 3 项、`verification` 1 项
- `spec_source_id = spec:forecast-cost`，`spec_version = 2`

### 4.2 构造下一次任务输入

由读回状态生成的真实 `next_task_input`：

```text
Next task: m2-b-task-002. Continue from PowerContext task m2-b-task-001
(artifact art_6ce6185ed51145bfb44d9150c23a4f83).
Completed: ["environment checked: local Windows + isolated pylibseekdb",
"SeekDB v1 imported and v2 transactionally activated"].
Remaining todos: ["restart the context module process",
"reload task state through the PowerContext API",
"inject the reloaded state into the next task context"].
Verification: [{"name": "seekdb-active-version", "status": "PASS", ...}].
Use these persisted facts; do not repeat completed steps.
```

这不是从模板硬编码生成的一行文本；上面的 `completed`、`todos`、`verification` 都来自刚读回的 `TaskState`。

### 4.3 实际调用 `context/prepare`

```http
POST /v1/context/prepare
Content-Type: application/json

{
  "scope_id": "scp_1bhyqzd28b9hj8ba7tn400ek4a",
  "query": "<the next_task_input above>",
  "max_bytes": 12000
}
```

实际响应（200，`response_bytes = 1830`，请求 ID `e4eaa18ef338595b`）：

- `schema = powercontext.prepared-context.v1`
- `status = ready`
- `content` 包含 `BEGIN_POWERCONTEXT_PREPARED_CONTEXT_V1` 和 artifact citation：
  `{"artifact_ref":{"family":"atomic-memory","artifact_id":"art_6ce6185ed51145bfb44d9150c23a4f83","revision":1}}`

### 4.4 写 `m2-b-task-002`

在同一新进程中，将 `context_used=true`、`prior_task_id=m2-b-task-001`、`prior_artifact_id=art_6ce...` 写入新状态，再通过 artifact API 落库：

- 新 `artifact_id = art_f14454c08b984feeb05469900ad7243c`
- `revision = 1`
- 状态字段 `sequence = 1`（task-002 自己的第一个版本）
- 请求 ID `490f0c78d457e664`，201，响应 240 bytes

## 5. 再次重启后读取、校验与二次使用（`verify`，PID 26724）

### 5.1 读回最新状态

`POST /v1/atomic-memory/list` 返回 200，`response_bytes = 4076`，请求 ID `a7b0d637be60742d`。`load("m2-b-task-002")` 先按 `task_id` 过滤，再取该任务的最大 `sequence`；读回：

```json
{
  "task_id": "m2-b-task-002",
  "status": "ready",
  "completed": [
    "environment checked: local Windows + isolated pylibseekdb",
    "SeekDB v1 imported and v2 transactionally activated",
    "reloaded task state after a process restart"
  ],
  "todos": [
    "restart the context module process",
    "reload task state through the PowerContext API",
    "inject the reloaded state into the next task context",
    "record the resulting task or artifact id"
  ],
  "context_snapshot": {
    "context_used": true,
    "prior_task_id": "m2-b-task-001",
    "prior_artifact_id": "art_6ce6185ed51145bfb44d9150c23a4f83"
  }
}
```

### 5.2 单条 artifact 读回

```http
GET /v1/scopes/scp_1bhyqzd28b9hj8ba7tn400ek4a/artifacts/atomic-memory/art_f14454c08b984feeb05469900ad7243c
```

实际响应（200，`response_bytes = 3178`，请求 ID `23716cb2a87019b6`），包含 `content.text`、`content_digest`、`created_at`。`artifact_get_matches = true`。

### 5.3 二次 `context/prepare`

```http
POST /v1/context/prepare
{
  "scope_id": "scp_1bhyqzd28b9hj8ba7tn400ek4a",
  "query": "Verify that task m2-b-task-002 was persisted and can be reused",
  "max_bytes": 16000
}
```

实际响应（200，`response_bytes = 4519`，请求 ID `c177c5451e0cd4d1`，`status = ready`），其中同时包含 `m2-b-task-001` 和 `m2-b-task-002` 两个 artifact 的 citation。`second_prepare_includes_task = true`。

## 6. 全部 API 请求记录

| 阶段 | 时间 (UTC) | 方法 | 路径 | HTTP | request_id | response bytes |
|---|---|---|---|---|---:|---:|
| init | 04:22:52 | POST | `/v1/scopes` | 201 | `e973705323bd4844` | 309 |
| init | 04:22:52 | POST | `/v1/atomic-memory/list` | 200 | `359e91c330bf2ad1` | 31 |
| init | 04:22:52 | POST | `/v1/atomic-memory/list` | 200 | `db8af3ec89b16329` | 31 |
| init | 04:22:52 | POST | `/v1/scopes/{scope_id}/artifacts` | 201 | `e3080d0acd100e2c` | 240 |
| resume | 04:22:53 | POST | `/v1/atomic-memory/list` | 200 | `0384bab6b981e33c` | 1240 |
| resume | 04:22:53 | POST | `/v1/context/prepare` | 200 | `e4eaa18ef338595b` | 1830 |
| resume | 04:22:53 | POST | `/v1/atomic-memory/list` | 200 | `4f52496661ddd6a5` | 1240 |
| resume | 04:22:53 | POST | `/v1/scopes/{scope_id}/artifacts` | 201 | `490f0c78d457e664` | 240 |
| verify | 04:22:53 | POST | `/v1/atomic-memory/list` | 200 | `a7b0d637be60742d` | 4076 |
| verify | 04:22:53 | GET | `/v1/scopes/{scope_id}/artifacts/atomic-memory/art_f144...` | 200 | `23716cb2a87019b6` | 3178 |
| verify | 04:22:53 | POST | `/v1/context/prepare` | 200 | `c177c5451e0cd4d1` | 4519 |

每一条请求的实际 `started_at`、`finished_at`、`method`、`path`、`status`、`request_id`、`etag`、请求 body、响应 body 和响应字节数均在三个 JSON 文件的 `requests` 数组中。令牌从未写入本地证据文件或日志。

## 7. 断言汇总

来自 [m2b_resume.json](m2b_resume.json)：

| 断言 | 结果 |
|---|---|
| `state_reloaded_after_restart` | `true` |
| `artifact_id_recovered` | `true` |
| `context_prepare_used_state` | `true` |
| `second_artifact_created` | `true` |
| `second_sequence_is_one` | `true` |

来自 [m2b_verify.json](m2b_verify.json)：

| 断言 | 结果 |
|---|---|
| `state_reloaded_after_second_restart` | `true` |
| `completed_preserved` | `true` |
| `todos_preserved` | `true` |
| `verification_preserved` | `true` |
| `context_used_marker` | `true` |
| `prior_artifact_recorded` | `true` |
| `artifact_get_matches` | `true` |
| `second_prepare_includes_task` | `true` |

全部 13 项断言为 `true`。

## 8. 复现命令

```powershell
cd D:\OceanBase-2026\powercontext-minimax\minimax
$env:POWERCONTEXT_BASE_URL = "http://192.168.253.128:18001"
$env:POWERCONTEXT_ACCESS_TOKEN = "<from environment; never persisted>"
.\.venv-seekdb\Scripts\python.exe -B scripts\m2b_powercontext_roundtrip.py init
.\.venv-seekdb\Scripts\python.exe -B scripts\m2b_powercontext_roundtrip.py resume
.\.venv-seekdb\Scripts\python.exe -B scripts\m2b_powercontext_roundtrip.py verify
```

三个命令分别运行在独立进程中，退出码均为 `0`。

> **M3 注（历史地址说明）：** 上面的 `http://192.168.253.128:18001` 是 M2 当时
> 实际使用的 VM 代理地址，保留为历史记录；它不是项目的通用默认值，也不是 M3
> 一键脚本的要求。M3 的 `.env.example` 默认是 `http://127.0.0.1:18000`，实际地址
> 以运行环境为准。PowerContext 是外部服务，本项目不会自动创建它。

## 结论

**PASS。** PowerContext 真正参与了空状态创建、任务状态写入、进程重启后的状态读回、`context/prepare` 组装、下一次任务输入生成、二次写入和再次重启读回；13 项断言全部通过。限制说明：M2-B 验证的是**上下文模块进程**的重启，不是对 VM 上 PowerContext 服务本身做重启；服务重启不在本阶段授权范围内，也没有被执行。