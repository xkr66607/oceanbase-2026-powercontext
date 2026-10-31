# Official Six-Item Acceptance Matrix — M2

- **Scope:** M2-A / M2-B / M2-C end-to-end loop
- **Date:** 2026-10-31
- **Final M2 verdict:** **PASS**
- **Status vocabulary:** `PASS` / `PARTIAL` / `FAIL` / `NOT VERIFIED`

> `RED BASELINE` is test evidence, not a formal acceptance status. Item 6 is
> only marked `PASS` after the same tests passed with the implementation.

## Matrix

| # | Official requirement | M2 judgment | Evidence | Boundary / note |
|---:|---|---|---|---|
| 1 | 能够运行：干净环境可以初始化、启动并执行验证样例 | **PASS** | Isolated venv `minimax/.venv-seekdb`; empty SeekDB `minimax_m2` initialized; `SELECT VERSION()` = `5.7.25-OceanBase seekdb-v1.4.0.0`; 102 SQL statements; 13 Python tests OK; 10 Node tests pass | Local clean-room, not a Docker clean-machine run. No existing service was started/stopped/modified. |
| 2 | MiniMax 实际参与：有本次任务、上下文和实际代码修改记录 | **PASS** | Session `mvs_2dca9aea83b6443cb0c3a8d72f2253ab`; `MiniMax-M3.1-Flash` / `minimax` / `anthropic-messages`; native `read`/`edit`/`bash`; 18 tool-call assistant turns / 25 toolCall parts; 3 `edit` calls total (2 target-code edits in `src/metrics.mjs`, 1 temporary `_spec_spotcheck.mjs`); diff `m2c_metrics.diff` | MiniMax edited only `src/metrics.mjs`; tests untouched. |
| 3 | 上下文正确：输出包含有效规格、代码和测试来源；规格更新后重新导入必须使用更新内容 | **PASS** | v1 `active=1`; v2 `active=2`; v1 `superseded`; v1 chunks `is_current=0`; v2-only retrieval; `m2c_context_bundle.json` contains spec v2 + code + two tests + task state | v1 remains auditable but is not returned as active. |
| 4 | 数据库实际参与：seekdb/OceanBase 存储工程资料或索引，实际查询结果用于任务上下文 | **PASS** | Real DDL; `VECTOR(1024)` + HNSW/cosine; FULLTEXT ngram; `SHOW INDEX`; `COSINE_DISTANCE` results; persisted trace rows `m2a-v1-retrieval` / `m2a-v2-retrieval` | Embedded SeekDB, not a remote OceanBase cluster. |
| 5 | 状态能够复用：从空状态保存任务，重启模块后读取并使用 | **PASS** | Empty `items: []`; artifacts `art_6ce6185ed51145bfb44d9150c23a4f83` and `art_f14454c08b984feeb05469900ad7243c`; PIDs 36168/31988/26724; 13/13 assertions; `context/prepare` ready | “Restart” = three fresh context-module processes; the PowerContext service itself was not restarted. |
| 6 | 代码修改有效：修改前目标功能测试因功能未实现而失败，修改后通过，回归测试通过 | **PASS** | Red: `tests 10 / pass 4 / fail 6 / exit 1`; Green: `10/10 / exit 0`; target `6/6`; regression `4/4`; test hashes unchanged | Red baseline is test evidence; PASS is based on green + unchanged tests. |

## Summary

| Result | Count |
|---|---:|
| PASS | **6** |
| PARTIAL | 0 |
| FAIL | 0 |
| NOT VERIFIED | 0 |

## Detailed evidence

### Item 1 — 能运行

- Environment: Windows 11 `10.0.22621-SP0`; Node `v24.15.0`; Python `3.12.9`.
- SeekDB: `pylibseekdb==1.4.0.post2`; `SELECT VERSION()` returned
  `5.7.25-OceanBase seekdb-v1.4.0.0`.
- Empty-state query returned `[[0]]` for spec versions and evidence.
- M2-A executed 102 SQL statements and exited `0`; all 10 assertions true.
- Python: `Ran 13 tests ... OK`, exit `0`.
- Node: `10/10 pass`, exit `0`.
- Evidence: [M2_SEEKDB_EVIDENCE.md](M2_SEEKDB_EVIDENCE.md),
  [m2a_seekdb_run.json](m2a_seekdb_run.json),
  [tests/m2c-python-tests.txt](tests/m2c-python-tests.txt),
  [tests/m2c-final-node-test.txt](tests/m2c-final-node-test.txt).

> Boundary: this is an isolated local clean-room. A Docker/clean-VM
> deployment was not run; that remains a residual, non-blocking gap documented
> in [M2_COMPLETION_REPORT.md](M2_COMPLETION_REPORT.md).

### Item 2 — MiniMax 实际参与

- Real archived session: `mvs_2dca9aea83b6443cb0c3a8d72f2253ab`.
- Model metadata from raw messages: provider `minimax`, model
  `MiniMax-M3.1-Flash`, API `anthropic-messages`.
- Native tools observed: `read`, `edit`, `bash`, `write`, `glob`.
- 18 assistant turns contain tool calls, with 25 toolCall parts total (`bash`
  15, `read` 5, `edit` 3, `glob` 1, `write` 1).
- Three `edit` tool results: two target-code edits in `...\src\metrics.mjs`
  (`Successfully replaced 1 block(s)` each) and one temporary
  `_spec_spotcheck.mjs` edit; the scratch file was deleted and is not counted as
  target-code change.
- MiniMax itself ran the red baseline (`6 failed / 4 passed / exit 1`) and the
  green suite (`10/10 / exit 0`).
- Evidence: [M2_MINIMAX_CODE_SESSION.md](M2_MINIMAX_CODE_SESSION.md),
  [minimax_session/messages.jsonl](minimax_session/messages.jsonl),
  [m2c_metrics.diff](m2c_metrics.diff).

### Item 3 — 上下文正确

- Active spec after v1 import: `active_version = 1`.
- After v2 import: `active_version = 2`; v1 `status = superseded`; v1 chunks
  `is_current = 0`; v2 chunks `is_current = 1`.
- v2 retrieval returned only version 2 chunks:
  `spec:forecast-cost:v2:c01`, `c02`, `c04`.
- Context bundle:
  `task_id = m2-b-task-002`, `spec_version = 2`,
  `code = code:metrics`, `tests = test:forecast-cost + test:metrics-existing`,
  `task_state_loaded = true`.
- Evidence: [M2_SEEKDB_EVIDENCE.md](M2_SEEKDB_EVIDENCE.md),
  [m2c_context_bundle.json](m2c_context_bundle.json).

### Item 4 — 数据库实际参与

- Actual tables: `mm_spec_sources`, `mm_spec_versions`, `mm_spec_chunks`,
  `mm_evidence`, `mm_retrieval_trace`.
- Actual index types: `VECTOR` (HNSW/cosine), `FULLTEXT` (ngram), `BTREE`.
- Actual retrieval used `COSINE_DISTANCE(embedding, ...)` and returned real
  distances (e.g. v2 `0.48705268060533036`).
- Actual trace rows persisted in `mm_retrieval_trace` and were read back in a
  new process.
- Evidence: [M2_SEEKDB_EVIDENCE.md](M2_SEEKDB_EVIDENCE.md),
  [m2a_sql_log.txt](m2a_sql_log.txt),
  [m2a_live_state.json](m2a_live_state.json).

### Item 5 — 状态能够复用

- Empty state: `items: []`.
- Init process (PID 36168) wrote `m2-b-task-001` artifact
  `art_6ce6185ed51145bfb44d9150c23a4f83`.
- Resume process (PID 31988) loaded it via the API, generated the next task
  input, called `context/prepare` (ready), and wrote `m2-b-task-002` artifact
  `art_f14454c08b984feeb05469900ad7243c`.
- Verify process (PID 26724) loaded again, `GET` the artifact, and prepared
  context including both tasks.
- Evidence: [M2_POWERCONTEXT_EVIDENCE.md](M2_POWERCONTEXT_EVIDENCE.md),
  [m2b_init.json](m2b_init.json),
  [m2b_resume.json](m2b_resume.json),
  [m2b_verify.json](m2b_verify.json).

### Item 6 — 代码修改有效

- Target tests before: 6 failed, 4 passed, exit 1;
  `metrics.forecastCost is not a function`.
- Target tests after: 6/6 pass, exit 0.
- Regression after: 4/4 pass, exit 0.
- Full suite after: 10/10 pass, exit 0.
- Test file hashes unchanged:
  `094cc34a...` and `910f6ed7...`.
- Static scan: 0 skip/only/todo; 0 `assert.ok(true)`; 0
  `assert.equal(true, true)`.
- Evidence: [M2_TEST_RESULTS.md](M2_TEST_RESULTS.md),
  [m2c_test_integrity.json](m2c_test_integrity.json),
  [m2c_red_baseline_session.txt](m2c_red_baseline_session.txt),
  [tests/m2c-final-node-test.txt](tests/m2c-final-node-test.txt).

## M1 → M2 transition

The M1 matrix ([docs/official-six-matrix.md](../docs/official-six-matrix.md))
was deliberately conservative: 0 PASS, 3 PARTIAL, 2 NOT VERIFIED, and 1 RED
BASELINE. M2 replaces those judgments with the six PASS results above. The M1
file is retained as historical evidence of the baseline, not as the current
acceptance state.

## Final status

**PASS.** All six official items have executable M2 evidence. The only
non-blocking boundary is that item 1 was verified in a local isolated
environment, not via Docker/clean-VM provisioning; no item is marked PARTIAL or
NOT VERIFIED for that reason.

## M3-A re-audit (2026-10-31)

The M2 judgments above are retained as the historical M2 verdict. M3-A
re-opened each item read-only and re-ran the commands that remain executable on
the current tree:

- **Source / evidence / command / result / reproduction** are now checked
  explicitly in [M3_OFFICIAL_EVIDENCE_AUDIT.md](M3_OFFICIAL_EVIDENCE_AUDIT.md).
- **MiniMax attribution** was cross-checked against `manifest.json`,
  `messages.jsonl`, `m2c_session_summary.json`, the code diff, and unchanged
  test hashes; it was not inferred from the narrative.
- **Current commands:** Python `13/13 OK`; Node full `10/10`, target `6/6`,
  regression `4/4`, all exit 0; M3 isolated demo and `verify-all` exit 0.
- **PowerContext:** M3 created a new scope
  `scp_245h3ynqgtc8cv5przp3pt7rnm` and artifacts
  `art_87e618efa5bc45a39fdf516a62bf133f` →
  `art_aede4750425f4b088c2ebe817cbf9438`; the service was already running and
  was not started, restarted, migrated, or modified by M3.
- **M3 matrix:** 6/6 PASS in the current M3 run; see
  [M3_COMPLETION_REPORT.md](M3_COMPLETION_REPORT.md) and
  [FINAL_EVIDENCE_INDEX.md](FINAL_EVIDENCE_INDEX.md).

The red baseline remains **historical evidence**, not a current replay result:
the current `metrics.mjs` already contains `forecastCost`. This is an honesty
boundary, not a downgrade of item 6; the green result and the unchanged tests
are independently re-run.