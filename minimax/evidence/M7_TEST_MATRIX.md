# M7 测试矩阵与分层边界

- 日期：2026-10-31
- HEAD：`52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`
- 结论：A/B/C/D/E1 层通过；**E2 仍未验证**。E1 通过不可替代 E2。

## 1. 层级总表

| 层 | 真实对象 | 本轮测试 / 命令 | 结果 | 证据 |
|---|---|---|---|---|
| A | Python 单元、内存适配器、证据 guard | `python -B -m unittest discover -s tests -t . -v` | **PASS**：60 tests OK，exit 0；其中 M7 新增 21 条 | `m7_python_tests.txt` |
| B | Node 目标功能 `forecast-cost.test.mjs` | `node --test tests/forecast-cost.test.mjs` | **PASS**：6 pass / 0 fail | `m7_node_target.txt` |
| C | Node 回归 `metrics.test.mjs` | `node --test tests/metrics.test.mjs` | **PASS**：4 pass / 0 fail；全量 10/10 | `m7_node_regression.txt`、`m7_node_full.txt` |
| D | 真实嵌入式 SeekDB（`pylibseekdb` 文件库） | `verify_all.py` 的 SeekDB 检查 | **PASS**：v1→v2、v2-only retrieval、真实 `COSINE_DISTANCE`、context bundle | `m7_acceptance_result.json` |
| E1 | mock HTTP 服务 + 三个独立 OS 进程 | `python -B scripts/m7_e1_three_process.py` | **PASS**：26/26 checks；3 个唯一 PID；state 文件持久化 | `m7_e1_three_process.json`、`m7_e1_three_process_console.txt` |
| E2 | 真实 PowerContext HTTP + 三个独立 OS 进程 | `python -B scripts/m3_powercontext_roundtrip.py init` | **NOT VERIFIED**：无 token，exit 1 | `m7_e2_no_token.txt` |

> A 层不是“真实 SeekDB”；D 层才使用真实 `pylibseekdb`。E1 不是“真实
> PowerContext”；E2 才使用外部 PowerContext。不能把 A 或 E1 的结果说成 D
> 或 E2 的 PASS。

## 2. 各层证明什么、不证明什么

| 层 | 证明 | 不证明 |
|---|---|---|
| A | 纯函数/契约/负向 guard、独立 save/get、独立 expected/fetched | 真实 HTTP、真实数据库、真实外部服务 |
| B/C | 目标源码的 Node 行为和既有回归 | Python 适配器、PowerContext 或 SeekDB |
| D | 真实嵌入式 SeekDB 的查询、版本、上下文 bundle | 外部 PowerContext 或三个独立进程 |
| E1 | CLI/协议、三个进程、状态文件、mock HTTP 的 wire shape | 真实 PowerContext API、真实 token、真实服务 |
| E2 | 真实 PowerContext HTTP 与跨进程状态复用 | —（当前未执行，不能声称） |

## 3. M7 新增测试的正负向明细

### 3.1 State recovery：9 条

文件：`tests/unit/test_m7_state_recovery.py`。

| 类型 | 测试 | 断言 |
|---|---|---|
| 正向 | `test_expected_and_fetched_are_independent_and_equal` | expected 字面量与 fetched 真实反序列化对象不同，10 个字段相等 |
| 负向 | `test_task_id_mismatch_fails` | 只有 task_id 为 False |
| 负向 | `test_objective_mismatch_fails` | 只有 objective 为 False |
| 负向 | `test_status_mismatch_fails` | 只有 status 为 False |
| 负向 | `test_completed_mismatch_fails` | 只有 completed 为 False |
| 负向 | `test_todo_mismatch_fails` | 只有 todo 为 False |
| 负向 | `test_verification_mismatch_fails` | 只有 verification 为 False |
| 负向 | `test_context_snapshot_mismatch_fails` | 只有 context_snapshot 为 False |
| 负向 | `test_artifact_id_mismatch_fails_recovery` | artifact_id 错误使 `artifact_get_matches=False`，state 仍保持 True |

### 3.2 Artifact read-back：11 条

文件：`tests/unit/test_m7_artifact_readback.py`。

| 类型 | 测试 | 断言 |
|---|---|---|
| 正向 | `test_save_and_get_are_independent_objects` | save/get 不是同一对象且身份一致 |
| 正向 | `test_independent_responses_pass_positive_path` | 独立 save/read 仍通过 |
| 负向 | `test_wrong_artifact_id_fails` | artifact_id 检查 False |
| 负向 | `test_wrong_scope_id_fails` | scope_id 检查 False |
| 负向 | `test_wrong_family_fails` | **family** 检查 False |
| 负向 | `test_wrong_revision_fails` | revision 检查 False |
| 负向 | `test_wrong_content_text_fails` | content.text 检查 False |
| 负向 | `test_wrong_content_payload_fails` | content_payload 检查 False |
| 负向 | `test_wrong_content_digest_fails` | content_digest 检查 False |
| 负向 | `test_wrong_family_does_not_hide_other_identity_checks` | 只 family False，artifact/scope 仍 True |
| 负向 | `test_non_object_fails` | 非对象响应整体 False |

### 3.3 E1 三进程：1 条 integration test

文件：`tests/integration/test_m7_three_process.py`。

- `init` / `resume` / `verify` 三个真实 OS 子进程；
- 每个子进程 assert 全为 true；
- PID 集合大小为 3；
- state 文件包含 task/artifact 一、二；
- verify 进程的 `context_snapshot.prior_artifact_id` 指向第一个 artifact；
- verify 进程的 completed 包含“Reloaded prior state in a new Python process”；
- `e2_verified=false`，`real_powercontext_api=false`。

## 4. 全量回归命令与结果

| 命令（在 `minimax/`） | 退出码 | 结果 | 证据 |
|---|---:|---|---|
| `.\.venv-seekdb\Scripts\python.exe -B -m unittest discover -s tests -t . -v` | 0 | 60 tests OK | `m7_python_tests.txt` |
| `node --test`（`examples/target_project`） | 0 | 10 pass / 0 fail | `m7_node_full.txt` |
| `node --test tests/forecast-cost.test.mjs` | 0 | 6 pass / 0 fail | `m7_node_target.txt` |
| `node --test tests/metrics.test.mjs` | 0 | 4 pass / 0 fail | `m7_node_regression.txt` |
| `.\.venv-seekdb\Scripts\python.exe -B scripts/verify_all.py --output evidence/m7_acceptance_result.json` | 2 | 33 checks = 32 PASS + 1 NOT VERIFIED；matrix 5 PASS + 第 5 项 NV | `m7_verify_console.txt`、`m7_acceptance_result.json` |
| `.\.venv-seekdb\Scripts\python.exe -B scripts/m7_patch_roundtrip.py` | 0 | 16/16 checks；前向/反向各 1 文件，无 skip；反向源为正向结果 | `m7_patch_roundtrip_result.json` |
| `.\.venv-seekdb\Scripts\python.exe -B scripts/m7_e1_three_process.py --output evidence/m7_e1_three_process.json` | 0 | 26/26 E1 checks；3 PID | `m7_e1_three_process.json` |
| `.\.venv-seekdb\Scripts\python.exe -B scripts/check_evidence_links.py` | 0 | 36 个 Markdown 本地链接可解析 / 0 broken | `m7_link_check_console.txt` |
| `.\.venv-seekdb\Scripts\python.exe -B -m compileall -q context_module scripts tests` | 0 | 无错误 | `m7_python_compile.txt` |
| `.\.venv-seekdb\Scripts\python.exe -B scripts/m7_static_scan.py --output evidence/m7_static_scan.txt` | 0 | 12 个测试文件 weak_total=0；真实 secret 0；占位 token 2 | `m7_static_scan.txt` |
| PowerShell `Parser::ParseFile`（5 个 `.ps1`） | 0 | 5/5 可解析（4 个项目脚本 + venv Activate） | `m7_powershell_parse.txt` |
| `.\.venv-seekdb\Scripts\python.exe -B scripts/m7_hash_check.py --output evidence/m7_hash_check.json` | 0 | 9 个受保护文件全部匹配 | `m7_hash_check.json` |
| `python -B` 生成 M5 修正哈希对照 | 0 | 5 个 M5 文件变化；旧清单保留 | `m7_m5_correction_hashes.json` |
| `.\.venv-seekdb\Scripts\python.exe -B scripts/m3_powercontext_roundtrip.py init`（无 token） | 1 | `POWERCONTEXT_ACCESS_TOKEN is required`；E2 未执行 | `m7_e2_no_token.txt` |

## 5. E1 与 E2 的硬边界

| 维度 | E1 | E2 |
|---|---|---|
| 服务 | 本地文件后端 mock HTTP | 真实 PowerContext 1.4.0 |
| 客户端 | 3 个独立 `python.exe` | 3 个独立 `python.exe`（计划） |
| 状态持久化 | mock JSON 文件 | PowerContext 服务端 |
| token | 固定测试 token | 真实 `POWERCONTEXT_ACCESS_TOKEN` |
| 本轮状态 | PASS | **NOT VERIFIED** |
| 可以声称 | 协议/CLI/三进程边界通过 | 只能声称“未执行”，不能声称 PASS |

E1 的 3 个 PID 每轮会变，以 `m7_e1_three_process.json` 的 `pids` 为准。
E1 的 mock 响应不是 PowerContext 的实际服务行为；它只证明客户端和状态边界。

## 6. 证据文件的阅读顺序

1. 本矩阵；
2. [M7_EXECUTION_LOG.md](M7_EXECUTION_LOG.md)：命令和修复细节；
3. [M7_COMPLETION_REPORT.md](M7_COMPLETION_REPORT.md)：结论和 8 个回答；
4. `m7_patch_roundtrip_result.json`：真实 diff 的正反向字节证据；
5. `m7_e1_three_process.json`：三进程与 mock 边界；
6. `m7_acceptance_result.json`：33 项验收和 1 项 NV；
7. `m7_python_tests.txt`、`m7_node_*.txt`：原始控制台；
8. `m7_hash_check.json`：受保护文件哈希；
9. `m7_m5_correction_hashes.json`：M5 历史清单与 M7 修正后的差异。

最终复核不应把 E1 的 PASS 写成 E2 的 PASS，也不应把
`verify_all` 的 `PARTIAL` 写成全绿。