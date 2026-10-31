# Official six-item acceptance matrix (M1 historical state)

> **Historical document.** This is the M1 baseline matrix, retained for
> traceability. The current M2 acceptance matrix is
> [`evidence/OFFICIAL_ACCEPTANCE_MATRIX.md`](../evidence/OFFICIAL_ACCEPTANCE_MATRIX.md).
> M2 supersedes the M1 judgments below.

This matrix is deliberately conservative. M1 is a skeleton/baseline phase; it
does **not** claim that the six official items already pass.

| # | Official requirement | M1 evidence | M1 judgment | What M2 must add |
|---|---|---|---|---|
| 1 | 能够运行：干净环境可以初始化、启动并执行验证样例 | 13 Python unit/integration tests pass on Python 3.12.9; offline smoke returns a context; target fixture runs on Node v24.15.0; no Docker/clean-machine run yet | **PARTIAL** | Docker Compose, clean-machine runbook, health/start/sample proof |
| 2 | MiniMax 实际参与：有本次任务、上下文和实际代码修改记录 | MiniMax Code is installed/configured (`MiniMax-M3.1-Flash`, worker tools include read/write/edit/bash); M1 has only an integration plan; no MiniMax edit exists | **NOT VERIFIED** | MiniMax Code session, context bundle, real diff, red→green logs, UID/screenshot |
| 3 | 上下文正确：输出包含有效规格、代码和测试来源；规格更新后重新导入必须使用更新内容 | v1/v2 share `source_id`; v2 becomes active, v1 is superseded; 13 tests prove replacement and context assembly; actual seekdb not wired | **PARTIAL** | seekdb-backed version transaction; retrieval filters active; real citations |
| 4 | 数据库实际参与：seekdb/OceanBase 存储工程资料或索引，实际查询结果用于任务上下文 | Adapter ports, schema design, and in-memory reference only; no seekdb instance/table/index/query | **NOT VERIFIED** | `pylibseekdb`, DDL, VECTOR/FULLTEXT, `SHOW INDEX`, query trace used in context |
| 5 | 状态能够复用：从空状态保存任务，重启模块后读取并使用 | In-memory `TaskState` save/load and context test; no process restart; no real PowerContext adapter | **PARTIAL** | PowerContext mapping, empty-state save, process restart, reload, continue |
| 6 | 代码修改有效：修改前目标功能测试因功能未实现而失败，修改后通过，回归测试通过 | `tests/metrics.test.mjs`: 4 pass; `tests/forecast-cost.test.mjs`: 6 fail because `forecastCost` absent; regression baseline preserved | **RED BASELINE ESTABLISHED** (not PASS) | MiniMax Code implements feature; target passes; full regression passes; diff/log evidence |

## Summary

| Metric | Value |
|---|---|
| PASS | 0 |
| PARTIAL | 3 (items 1, 3, 5) |
| NOT VERIFIED | 2 (items 2, 4) |
| RED BASELINE | 1 (item 6) |
| M1 readiness | Structure ready; official acceptance not ready |

## Evidence commands

### Item 1 / Python context

```powershell
C:\Users\谢开然\AppData\Local\Programs\Python\Python312\python.exe -m unittest discover -s tests -t . -v
```

Result: `Ran 13 tests ... OK`, exit 0.

### Item 1 / target fixture

```powershell
cd examples/target_project
node --test/metrics.test.mjs
node --test/forecast-cost.test.mjs
node --test
```

Result: 4 pass; 6 fail; full run 4 pass / 6 fail, exit 1. This is the intended
red baseline, not an environment failure.

### Item 3 / spec update

Covered by:

- `tests/unit/test_spec_versions.py`
- `tests/integration/test_spec_update_flow.py`

### Item 5 / state contract

Covered by `tests/unit/test_context_builder.py`, using
`InMemoryTaskStateStore`. This is a contract test, not restart evidence.

### Items 2 and 4

No executable evidence yet. M1 only provides the integration plan and adapter
boundaries; this is why they are NOT VERIFIED rather than PASS or PARTIAL.

## M2 gate (completed)

> **Status: completed.** The M2 evidence is in
> [`../evidence/M2_COMPLETION_REPORT.md`](../evidence/M2_COMPLETION_REPORT.md).
> The items below are retained as the original M1-to-M2 gate; they are not a
> current TODO list.

Before claiming official acceptance, M2 must produce:

1. Clean-environment `docker compose up --build` and a sample run.
2. MiniMax Code session/context/diff/test evidence.
3. seekdb `SHOW INDEX`, row counts, and a query trace used by `/api/context`.
4. Spec v1→v2 re-import with old content absent from the active context.
5. Save/restart/load/use task evidence.
6. Target test red→green plus regression.

Until then, M1 remains a **baseline and structure** phase.