# 最终证据索引

- **项目：** MiniMax SDD Context Module
- **工作树：** `D:\OceanBase-2026\powercontext-minimax`
- **分支 / HEAD：** `minimax/sdd-context` / `52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`
- **索引生成：** 2026-10-31
- **状态词：** `实际执行` / `历史归档` / `只读核对` / `未验证`
- **原则：** 历史证据不删除；M7 对 M5 的错误结论只做原位 **[M7 更正]** 标注，
  不覆盖原始命令/退出码；本文补 M7 索引，并在 §7.1 追加 M9 索引。

> 表中的 `HEAD` 指 M2 锁定的 `52f5f60f…`。M2 证据是在该基线上生成的；M3
> 证据是在同一基线上新增 `minimax/` 文件生成的。`实际执行` 不等于“任何机器都
> 能无条件重放”，边界见每行和 `M3_COMPLETION_REPORT.md`。

## 1. M0 — 调查与独立复审

| 文件 | 内容 / 证明 | 对应官方项 | 生成时间 | 代码版本 | 执行状态 |
|---|---|---|---|---|---|
| [m0/MINIMAX_M0_AUDIT_REPORT.md](m0/MINIMAX_M0_AUDIT_REPORT.md) | M0 生态调查、环境/SDK/API 证据、架构可行性；SHA256 `595671DD…` | 总体前置 | 2026-10-30 22:20 | M0 基线 | 实际执行（从 ecosystem 目录逐字节复制） |
| [m0/MINIMAX_M0_INDEPENDENT_REVIEW.md](m0/MINIMAX_M0_INDEPENDENT_REVIEW.md) | M0 独立复审，结论 REVISE、风险与复核清单；SHA256 `CCFFE8E1…` | 总体前置 | 2026-10-31 11:47 | M0 基线 | 实际执行（复制） |

原文件位于 `D:\OceanBase-2026\powercontext-ecosystem\`；复制到本目录是为了提交
自包含。未修改原文，也未删除原文件。

## 2. M1 — 授权、基线与独立复核

| 文件 | 内容 / 证明 | 对应官方项 | 生成时间 | 代码版本 | 执行状态 |
|---|---|---|---|---|---|
| [M1_EXECUTION_LOG.md](M1_EXECUTION_LOG.md) | M1 授权、worktree/分支/SHA、独立复核执行日志 | 前置 | 2026-10-31 12:06 | `52f5f60f` | 历史归档 |
| [M1_COMPLETION_REPORT.md](M1_COMPLETION_REPORT.md) | M1 REVISE 结论与整改项 | 前置 | 2026-10-31 12:06 | `52f5f60f` | 历史归档 |
| [docs/official-six-matrix.md](../docs/official-six-matrix.md) | M1 保守矩阵（0 PASS / 3 PARTIAL / 2 NOT VERIFIED / 1 RED），保留为历史 | 六项历史 | 2026-10-31 | `52f5f60f` | 历史归档（不是当前验收状态） |

## 3. M2 — SeekDB 实际查询

| 文件 | 内容 / 证明 | 对应官方项 | 生成时间 | 代码版本 | 执行状态 |
|---|---|---|---|---|---|
| [M2_SEEKDB_EVIDENCE.md](M2_SEEKDB_EVIDENCE.md) | DDL、索引、102 条 SQL、v1/v2 版本替换、真实距离、trace | 1/3/4 | 2026-10-31 12:51 | `52f5f60f` | 历史归档；当前命令可重跑 |
| [m2a_seekdb_run.json](m2a_seekdb_run.json) | M2-A 完整运行结果（10 断言 true） | 1/3/4 | 2026-10-31 12:42 | `52f5f60f` | 实际执行（M2-A） |
| [m2a_sql_log.txt](m2a_sql_log.txt) | 实际执行的 SQL 日志（102 条） | 4 | 2026-10-31 12:42 | `52f5f60f` | 实际执行 |
| [m2a_sql_key.sql](m2a_sql_key.sql) | 关键 SQL 摘录 | 4 | 2026-10-31 12:42 | `52f5f60f` | 实际执行 |
| [m2a_live_state.json](m2a_live_state.json) | 新进程读取的 live DB 状态 | 4 | 2026-10-31 12:42 | `52f5f60f` | 实际执行 |
| [M2_TEST_RESULTS.md](M2_TEST_RESULTS.md) | Python/Node 测试的原始结果与命令 | 1/6 | 2026-10-31 12:48 | `52f5f60f` | 历史归档 + 当前重跑 |

## 4. M2 — PowerContext 跨进程状态

| 文件 | 内容 / 证明 | 对应官方项 | 生成时间 | 代码版本 | 执行状态 |
|---|---|---|---|---|---|
| [M2_POWERCONTEXT_EVIDENCE.md](M2_POWERCONTEXT_EVIDENCE.md) | OpenAPI、Atomic Memory、三进程、artifact、`prepare` | 5 | 2026-10-31 12:52 | `52f5f60f` | 历史归档；当前 M3 新 scope 可重跑 |
| [m2b_init.json](m2b_init.json) | 空 state → scope → task-001 artifact `art_6ce618…` | 5 | 2026-10-31 12:22 | `52f5f60f` | 实际执行 |
| [m2b_resume.json](m2b_resume.json) | 新进程加载 task-001 → prepare → 保存 task-002 `art_f14454…` | 5 | 2026-10-31 12:22 | `52f5f60f` | 实际执行 |
| [m2b_verify.json](m2b_verify.json) | 第三进程加载 task-002、GET artifact、prepare；13/13 断言 | 5 | 2026-10-31 12:22 | `52f5f60f` | 实际执行 |
| [powercontext_openapi.json](powercontext_openapi.json) | 实际 `/openapi.json` 快照（116 paths） | 5 | 2026-10-31 12:14 | 服务 1.4.0 | 实际抓取 |
| [powercontext_docs.html](powercontext_docs.html) | 实际 `/docs` 页面快照 | 5 | 2026-10-31 12:14 | 服务 1.4.0 | 实际抓取 |

## 5. M2 — MiniMax 实际改码

| 文件 | 内容 / 证明 | 对应官方项 | 生成时间 | 代码版本 | 执行状态 |
|---|---|---|---|---|---|
| [M2_MINIMAX_CODE_SESSION.md](M2_MINIMAX_CODE_SESSION.md) | 会话身份、原生工具轨迹、红→绿、归属分析 | 2/6 | 2026-10-31 12:50 | `52f5f60f` | 历史归档（会话不可自动重放） |
| [minimax_session/manifest.json](minimax_session/manifest.json) | 原始 session ID `mvs_2dca…`、会话目录、文件路径 | 2 | 2026-10-31 12:32 | MiniMax Code 3.1.7 | 实际归档 |
| [minimax_session/messages.jsonl](minimax_session/messages.jsonl) | 45 条原始消息，含 model/provider；18 个含 toolCall 的 assistant 轮次 / 25 个 toolCall parts；`edit` 3 次（目标 2、临时 1）；SHA256 `2E9C3A9F…` | 2/6 | 2026-10-31 12:35 | MiniMax Code 3.1.7 | 历史归档（只读核对） |
| [minimax_session/m2c_session_summary.json](minimax_session/m2c_session_summary.json) | session/model/provider/api、tool 调用、改前/改后哈希、prompt 哈希 | 2/6 | 2026-10-31 12:37 | `MiniMax-M3.1-Flash` | 实际归档 |
| [minimax_session/m2c_prompt.txt](minimax_session/m2c_prompt.txt) | 完整任务输入（8681 B，SHA256 `6febec2a…`） | 2 | 2026-10-31 12:31 | 任务输入 | 实际归档 |
| [minimax_session/m2c_attachment.txt](minimax_session/m2c_attachment.txt) | 会话附件字节副本（同一 SHA256） | 2 | 2026-10-31 12:32 | 任务输入 | 实际归档 |
| [minimax_session/m2c_chat_message.txt](minimax_session/m2c_chat_message.txt) | 用户实际聊天文字（165 B） | 2 | 2026-10-31 12:37 | 任务输入 | 实际归档 |
| [minimax_session/m2c_final_message.md](minimax_session/m2c_final_message.md) | MiniMax 最终回复：只改 `metrics.mjs`、红/绿结果 | 2/6 | 2026-10-31 12:37 | `MiniMax-M3.1-Flash` | 历史归档 |
| [m2c_metrics.diff](m2c_metrics.diff) | 实际 unified diff；仅 `metrics.mjs` | 2/6 | 2026-10-31 12:36 | 改前 `23fa4a7e…` → 改后 `cfe12e3a…` | 实际生成并核对 |
| [m2c_red_baseline_session.txt](m2c_red_baseline_session.txt) | MiniMax 自跑红基线：`tests 10 / pass 4 / fail 6 / exit 1` | 6 | 2026-10-31 12:37 | 改前 `23fa4a7e…` | 历史执行（不可直接重放） |
| [m2c_minimax_test_output.txt](m2c_minimax_test_output.txt) | MiniMax 自跑绿结果：`pass 10 / fail 0 / exit 0` | 6 | 2026-10-31 12:37 | 改后 `cfe12e3a…` | 历史执行 |
| [m2c_test_integrity.json](m2c_test_integrity.json) | 目标/回归测试 6/4、断言 30/13、0 skip/only/弱断言；文件哈希 | 2/6 | 2026-10-31 12:47 | `52f5f60f` | 实际生成 |
| [m2c_estimate_equivalence.json](m2c_estimate_equivalence.json) | `estimateCost` 8 用例等价性，mismatches `[]` | 6 | 2026-10-31 12:37 | 改后 `cfe12e3a…` | 实际执行 |
| [m2c_context_bundle.json](m2c_context_bundle.json) | M2-C 输入上下文：v2 + code 改前快照 + 测试 + PC state | 2/3 | 2026-10-31 12:40 | `52f5f60f` | 实际重建 |
| [tests/m2c-final-node-test.txt](tests/m2c-final-node-test.txt) | Node 10/10 原始输出 | 1/6 | 2026-10-31 12:47 | 改后 `cfe12e3a…` | 实际执行 |
| [tests/m2c-target-six.txt](tests/m2c-target-six.txt) | target 6/6 | 6 | 2026-10-31 12:47 | 改后 | 实际执行 |
| [tests/m2c-regression-four.txt](tests/m2c-regression-four.txt) | regression 4/4 | 6 | 2026-10-31 12:47 | 改后 | 实际执行 |
| [tests/m2c-python-tests.txt](tests/m2c-python-tests.txt) | Python 13/13 | 1 | 2026-10-31 12:47 | `52f5f60f` | 实际执行 |
| [screens/](screens/) | MiniMax UI 截图（任务输入、运行中、folder picker 等） | 2 | 2026-10-31 | 桌面应用 | 实际截图 |

## 6. M2 — 报告与矩阵

| 文件 | 内容 / 证明 | 对应官方项 | 生成时间 | 代码版本 | 执行状态 |
|---|---|---|---|---|---|
| [M2_EXECUTION_LOG.md](M2_EXECUTION_LOG.md) | M2-A/B/C 全执行日志与问题修复 | 1–6 | 2026-10-31 12:53 | `52f5f60f` | 历史归档 |
| [M2_COMPLETION_REPORT.md](M2_COMPLETION_REPORT.md) | M2 最终判定 PASS；六项 6 PASS | 1–6 | 2026-10-31 12:50 | `52f5f60f` | 历史归档；M3-A 复核确认 |
| [OFFICIAL_ACCEPTANCE_MATRIX.md](OFFICIAL_ACCEPTANCE_MATRIX.md) | 六项矩阵 + M3-A 追加复核节 | 1–6 | 2026-10-31 13:22 | `52f5f60f` | 实际核对 |

## 7. M3 — 本轮新增证据

| 文件 | 内容 / 证明 | 对应项 | 生成时间 | 代码版本 | 执行状态 |
|---|---|---|---|---|---|
| [M3_OFFICIAL_EVIDENCE_AUDIT.md](M3_OFFICIAL_EVIDENCE_AUDIT.md) | 六项源码/证据/命令/结果/复现；MiniMax 交叉核对 | 1–6 | 2026-10-31 13:34 | `52f5f60f` | 实际执行（只读重跑 + 检查） |
| [M3_EXECUTION_LOG.md](M3_EXECUTION_LOG.md) | M3 检查点 C0–C6、问题修复、命令与退出码 | 交付 | 2026-10-31 13:34 | `52f5f60f` | 实际记录 |
| [M3_COMPLETION_REPORT.md](M3_COMPLETION_REPORT.md) | M3 八问、六项矩阵、边界与最终结论 | 1–6 | 2026-10-31 13:25 | `52f5f60f` | 实际记录 |
| [m3_setup.json](m3_setup.json) | 当前树 `setup` 的 SeekDB v1/证据记录 | 1/4 | 2026-10-31 13:19 | `52f5f60f` | 实际执行 |
| [m3_demo_init.json](m3_demo_init.json) | `run-demo` 的 init 输出（active v1） | 1/3 | 2026-10-31 13:14 | `52f5f60f` | 实际执行 |
| [m3_demo_run.json](m3_demo_run.json) | v1/v2 上下文、检索距离、断言全 true | 3/4/6 | 2026-10-31 13:14 | `52f5f60f` | 实际执行 |
| [m3_demo_server.json](m3_demo_server.json) | HTTP server 健康 + v2 上下文（spec=2, code=1, tests=2） | 1/3 | 2026-10-31 13:14 | `52f5f60f` | 实际执行 |
| [m3_server_stdout.log](m3_server_stdout.log) | HTTP server 启动记录 | 1 | 2026-10-31 13:14 | `52f5f60f` | 实际执行 |
| [m3_server_stderr.log](m3_server_stderr.log) | 空 stderr | 1 | 2026-10-31 13:14 | `52f5f60f` | 实际执行 |
| [m3_powercontext/m3_pc_init.json](m3_powercontext/m3_pc_init.json) | M3 新 scope `scp_245h…` + task-001 `art_87e6…`；PID 13272 | 5 | 2026-10-31 13:14 | `52f5f60f` | 实际执行 |
| [m3_powercontext/m3_pc_resume.json](m3_powercontext/m3_pc_resume.json) | 新进程 PID 17800 加载 prior、prepare、保存 task-002 `art_aede…` | 5 | 2026-10-31 13:14 | `52f5f60f` | 实际执行 |
| [m3_powercontext/m3_pc_verify.json](m3_powercontext/m3_pc_verify.json) | 第三进程 PID 36920；8/8 断言 true（M3 旧脚本弱断言；M5 改为严格 12 项，未重跑） | 5 | 2026-10-31 13:14 | `52f5f60f` | 实际执行 |
| [m3_repro/01-setup-console.txt](m3_repro/01-setup-console.txt) | 从零副本 setup 完整控制台输出，SETUP PASS | 1 | 2026-10-31 13:20 | 从零副本（文件同源） | 实际执行（新 venv/new DB） |
| [m3_repro/02-run-demo-console.txt](m3_repro/02-run-demo-console.txt) | 从零副本 run-demo + HTTP + PC，DEMO PASS | 1/3/4/5 | 2026-10-31 13:21 | 从零副本 | 实际执行 |
| [m3_repro/03-verify-all-console.txt](m3_repro/03-verify-all-console.txt) | 从零副本 verify-all，34 checks PASS，六项 6/6，exit 0 | 1–6 | 2026-10-31 13:21 | 从零副本 | 实际执行 |
| [m3_repro/m3_setup.json](m3_repro/m3_setup.json) | 从零副本的 init 断言 | 1/4 | 2026-10-31 13:20 | 从零副本 | 实际执行 |
| [m3_repro/m3_demo_run.json](m3_repro/m3_demo_run.json) | 从零副本 v2 检索距离与上下文 | 3/4 | 2026-10-31 13:21 | 从零副本 | 实际执行 |
| [m3_repro/m3_demo_server.json](m3_repro/m3_demo_server.json) | 从零副本 HTTP 健康/上下文 | 1/3 | 2026-10-31 13:21 | 从零副本 | 实际执行 |
| [m3_repro/m3_acceptance_result.json](m3_repro/m3_acceptance_result.json) | 从零副本完整验收（overall PASS, 34 checks） | 1–6 | 2026-10-31 13:21 | 从零副本 | 实际执行 |
| [m3_repro/04-clean-tree-partial.json](m3_repro/04-clean-tree-partial.json) | 无 `.data`/无 venv 的源码副本验证：本地 31 checks PASS，PC 未配置 1 项 NOT VERIFIED，诚实返回 PARTIAL/exit 2 | 1/3/4/6 | 2026-10-31 13:31 | 最终脚本 | 实际执行（无本地缓存） |
| [m3_acceptance_result.json](m3_acceptance_result.json) | **最终树**完整验收：35 checks PASS，六项矩阵 6/6，exit 0；SHA256 `556B3FCA…` | 1–6 | 2026-10-31 13:33 | `52f5f60f` | 实际执行（最终质量门，经 `verify-all.ps1`） |
| [m3_final_verify_console.txt](m3_final_verify_console.txt) | 最终一键验证完整控制台输出（含 35 条检查和 `OVERALL=PASS`）；SHA256 `FEC0864F…` | 1–6 | 2026-10-31 13:31 | `52f5f60f` | 实际执行 |
| [m3_repro/powercontext/m3_pc_init.json](m3_repro/powercontext/m3_pc_init.json) | 从零副本新 scope `scp_1fgn…` + task-001 `art_c4fd…` | 5 | 2026-10-31 13:21 | 从零副本 | 实际执行 |
| [m3_repro/powercontext/m3_pc_resume.json](m3_repro/powercontext/m3_pc_resume.json) | 从零副本 task-002 `art_faf3…` + prepare | 5 | 2026-10-31 13:21 | 从零副本 | 实际执行 |
| [m3_repro/powercontext/m3_pc_verify.json](m3_repro/powercontext/m3_pc_verify.json) | 从零副本 8/8 断言 true（M3 旧脚本弱断言；M5 未重跑） | 5 | 2026-10-31 13:21 | 从零副本 | 实际执行 |

### M5 修复证据（2026-10-31）

| 文件 | 内容 / 证明 | 对应问题 | 生成时间 | 代码版本 | 执行状态 |
|---|---|---|---|---|---|
| [M5_EXECUTION_LOG.md](M5_EXECUTION_LOG.md) | 四个修复、命令/退出码、受保护文件核对 | M4 P1/P2 | 2026-10-31 18:34 | `52f5f60f` | 实际执行 |
| [M5_COMPLETION_REPORT.md](M5_COMPLETION_REPORT.md) | 10 个复审问题、结论与边界 | M4 P1/P2 | 2026-10-31 18:34 | `52f5f60f` | 实际记录 |
| [M5_TEST_MATRIX.md](M5_TEST_MATRIX.md) | A–E 测试层级、39/10/6/4、33 checks | M4 P1/P2 | 2026-10-31 18:34 | `52f5f60f` | 实际记录 |
| [M5_REVIEW_START_HERE.md](M5_REVIEW_START_HERE.md) | 复审入口与复跑命令 | M4 | 2026-10-31 18:34 | `52f5f60f` | 实际记录 |
| [m5_acceptance_result.json](m5_acceptance_result.json) | 本轮 `verify_all`：33 checks = 32 PASS + 1 NV；matrix 5 PASS + item 5 NV；PARTIAL/exit 2 | 1–6 | 2026-10-31 18:31 | `52f5f60f` | 实际执行（无 token） |
| [m5_verify_console.txt](m5_verify_console.txt) | 本轮完整控制台输出 | 1–6 | 2026-10-31 18:31 | `52f5f60f` | 实际执行 |
| [m5_python_tests.txt](m5_python_tests.txt) | `Ran 39 tests ... OK`，exit 0 | A | 2026-10-31 18:32 | `52f5f60f` | 实际执行 |
| [m5_node_full.txt](m5_node_full.txt) | Node 10/10，exit 0 | B/C | 2026-10-31 18:32 | `52f5f60f` | 实际执行 |
| [m5_node_target.txt](m5_node_target.txt) | Node target 6/6，exit 0 | B | 2026-10-31 18:32 | `52f5f60f` | 实际执行 |
| [m5_node_regression.txt](m5_node_regression.txt) | Node regression 4/4，exit 0 | C | 2026-10-31 18:32 | `52f5f60f` | 实际执行 |
| [m5_link_check_console.txt](m5_link_check_console.txt) | 31 个 Markdown，`BROKEN_LINKS=0`，exit 0 | 交付 | 2026-10-31 18:35 | `52f5f60f` | 实际执行 |
| [m5_hash_check.json](m5_hash_check.json) | 冻结目标/测试/规格/messages/diff/历史结果哈希核对，全部 ok | 范围 | 2026-10-31 18:33 | `52f5f60f` | 实际执行 |
| [m5_powercontext_no_token.txt](m5_powercontext_no_token.txt) | `POWERCONTEXT_ACCESS_TOKEN is required`，exit 1；E 层未执行 | 5 | 2026-10-31 18:32 | `52f5f60f` | 阻塞/NOT VERIFIED |
| [m5_powershell_parse.txt](m5_powershell_parse.txt) | 4 个 `.ps1` Parser 检查，4/4 OK | 语法 | 2026-10-31 18:32 | `52f5f60f` | 实际执行 |
| [m5_static_scan.txt](m5_static_scan.txt) | 9 个测试文件 0 弱标记；4 个 M5 文档 + README 共 5 个文档 0 真实 secret（占位 token 不计） | 静态 | 2026-10-31 18:42 | `52f5f60f` | 实际执行；M7 已澄清文档数量/弱断言口径 |
| [m5_python_compile.txt](m5_python_compile.txt) | `compileall` exit 0 | 语法 | 2026-10-31 18:33 | `52f5f60f` | 实际执行 |
| [m5_git_apply_reverse_check.txt](m5_git_apply_reverse_check.txt) | **[M7 更正]** `git apply --reverse --check` exit 0 但实际 `Skipped patch`/0 files changed；该文件不能证明 diff 一致 | P2-1 | 2026-10-31 18:33 | `52f5f60f` | 无效检查（历史文件保留） |
| [m5_artifact_hashes.json](m5_artifact_hashes.json) | M5 代码/测试/4 份报告/原始日志共 23 个文件的字节数与 SHA256 清单；**M7 修正文档/加强 M5 测试后，旧清单仅作历史快照** | 交付 | 2026-10-31 18:42 | `52f5f60f` | 历史快照；当前差异见 `m7_m5_correction_hashes.json` |

### M7 质量整改证据（2026-10-31，最终复核入口）

| 文件 | 内容 / 证明 | 对应问题 | 生成时间 | 代码版本 | 执行状态 |
|---|---|---|---|---|---|
| [M7_REVIEW_START_HERE.md](M7_REVIEW_START_HERE.md) | 最终复核入口、M6 关闭表、八个回答 | M6→M7 | 2026-10-31 | `52f5f60f` | 实际记录 |
| [M7_COMPLETION_REPORT.md](M7_COMPLETION_REPORT.md) | M7 整改结论、全量结果、8 个问题逐条回答 | M6 P2/P3 | 2026-10-31 | `52f5f60f` | 实际记录 |
| [M7_TEST_MATRIX.md](M7_TEST_MATRIX.md) | A/B/C/D/E1/E2 分层与正负向明细 | M6 | 2026-10-31 | `52f5f60f` | 实际记录 |
| [M7_EXECUTION_LOG.md](M7_EXECUTION_LOG.md) | 根因、命令、字节哈希与回归 | M6 P2/P3 | 2026-10-31 | `52f5f60f` | 实际记录 |
| [m7_patch_roundtrip_result.json](m7_patch_roundtrip_result.json) | 真实 diff 前向/反向：10873 B/`cfe12e3a…`、7303 B/`23fa4a7e…`；1 file；无 skip | P2-M6-1 | 2026-10-31 | `52f5f60f` | 实际执行 |
| [m7_original_git_apply_diagnostic.json](m7_original_git_apply_diagnostic.json) | 原 `m2c_metrics.diff` 的 `Skipped patch`/0 files 诊断 | P2-M6-1 | 2026-10-31 | `52f5f60f` | 实际执行 |
| [m7_e1_three_process.json](m7_e1_three_process.json) | E1 mock HTTP + 3 个独立 PID + task-001→task-002；`e2_verified=false` | P2-M6-2 | 2026-10-31 | `52f5f60f` | 实际执行（E1） |
| [m7_acceptance_result.json](m7_acceptance_result.json) | 33 checks = 32 PASS + 1 NOT VERIFIED；matrix 5 PASS + item 5 NV；PARTIAL/exit 2 | 六项 | 2026-10-31 | `52f5f60f` | 实际执行（无 token） |
| [m7_python_tests.txt](m7_python_tests.txt) | `Ran 60 tests ... OK`，exit 0 | A/E1 | 2026-10-31 | `52f5f60f` | 实际执行 |
| [m7_node_full.txt](m7_node_full.txt) / [target](m7_node_target.txt) / [regression](m7_node_regression.txt) | Node 10/10、6/6、4/4 | B/C | 2026-10-31 | `52f5f60f` | 实际执行 |
| [m7_static_scan.txt](m7_static_scan.txt) | 12 个测试文件 weak_total=0；真实 secret 0；占位 token 2 | 静态 | 2026-10-31 | `52f5f60f` | 实际执行 |
| [m7_hash_check.json](m7_hash_check.json) | 9 个受保护文件与 M7 交付物哈希/大小核对 | 范围 | 2026-10-31 | `52f5f60f` | 实际生成 |
| [m7_m5_correction_hashes.json](m7_m5_correction_hashes.json) | M5 历史哈希清单 vs M7 修正后当前字节；5 个变化文件明确列出 | P3-M6-3 | 2026-10-31 | `52f5f60f` | 实际生成 |
| [m7_e2_no_token.txt](m7_e2_no_token.txt) | 真实 PowerContext 无 token：`POWERCONTEXT_ACCESS_TOKEN is required`，exit 1 | E2 | 2026-10-31 | `52f5f60f` | 阻塞/NOT VERIFIED |

> `m3_repro/` 的输出是从**隔离副本**产生的；副本位于
> `minimax/.data/m3-repro/worktree`，已被 `.gitignore` 忽略。不要把副本路径当作
> 交付源码路径；交付源码仍是本 `minimax/` 树。

### M9 收尾整改证据（2026-10-31，M10 复核入口）

| 文件 | 内容 / 证明 | 对应问题 | 生成时间 | 代码版本 | 执行状态 |
|---|---|---|---|---|---|
| [M9_REVIEW_START_HERE.md](M9_REVIEW_START_HERE.md) | M10 复核入口、检查清单、复现命令 | M8 P2 | 2026-10-31 | `52f5f60f` | 实际记录 |
| [M9_COMPLETION_REPORT.md](M9_COMPLETION_REPORT.md) | M8 P2 关闭、七问答复、官方六项、边界 | M8 P2 | 2026-10-31 | `52f5f60f` | 实际记录 |
| [M9_TEST_MATRIX.md](M9_TEST_MATRIX.md) | A/B/C/D/E1/E2、a–e 负向测试、真实 diff 矩阵 | M8 P2 | 2026-10-31 | `52f5f60f` | 实际记录 |
| [M9_EXECUTION_LOG.md](M9_EXECUTION_LOG.md) | 实际命令/退出码、修复细节、回归与安全边界 | M8 P2 | 2026-10-31 | `52f5f60f` | 实际记录 |
| [m9_metrics_roundtrip.diff](m9_metrics_roundtrip.diff) | 真实路径补丁：`a/minimax/...` → `b/minimax/...` | P2-M8-1 | 2026-10-31 | `52f5f60f` | 实际生成 |
| [m9_patch_roundtrip_result.json](m9_patch_roundtrip_result.json) | 30/30 checks；forward 1 file/after `cfe12e3a…`；reverse before `23fa4a7e…` | P2-M8-1 | 2026-10-31 | `52f5f60f` | 实际执行 |
| [m9_real_repo_reverse_check.txt](m9_real_repo_reverse_check.txt) | 实际仓库根反向 `--check/--stat` exit 0；`TARGET_UNCHANGED=True` | P2-M8-1 | 2026-10-31 | `52f5f60f` | 实际执行 |
| [m9_e1_three_process.json](m9_e1_three_process.json) | M9 mock 三进程：26/26、3 PIDs；`real_powercontext_api=false` | E1 | 2026-10-31 | `52f5f60f` | 实际执行（E1，不是 E2） |
| [m9_e2_three_process.json](m9_e2_three_process.json) | 真实 PowerContext VM 三进程：12/12、3 PIDs、digest 独立匹配 | E2 | 2026-10-31 | `52f5f60f` | 实际执行（真实服务） |
| [m9_e2/m3_pc_init.json](m9_e2/m3_pc_init.json) / [resume](m9_e2/m3_pc_resume.json) / [verify](m9_e2/m3_pc_verify.json) | E2 三阶段真实 API 原始输出 | E2 | 2026-10-31 | `52f5f60f` | 实际执行 |
| [m9_acceptance_live_result.json](m9_acceptance_live_result.json) | live `verify_all`：36/36 checks、六项 6/6、PASS/exit 0 | E2/六项 | 2026-10-31 | `52f5f60f` | 实际执行（真实服务） |
| [m9_acceptance_result.json](m9_acceptance_result.json) | 无 token 边界：PARTIAL/exit 2；仅说明本机未配置 token | E2 边界 | 2026-10-31 | `52f5f60f` | 历史边界 |
| [m9_python_tests.txt](m9_python_tests.txt) | `Ran 66 tests ... OK`，exit 0 | A/artifact | 2026-10-31 | `52f5f60f` | 实际执行 |
| [m9_artifact_tests.txt](m9_artifact_tests.txt) | artifact 定向测试 `Ran 17 tests ... OK`，含 a–e | P2-M8-2 | 2026-10-31 | `52f5f60f` | 实际执行 |
| [m9_node_full.txt](m9_node_full.txt) / [target](m9_node_target.txt) / [regression](m9_node_regression.txt) | Node 10/10、6/6、4/4 | B/C | 2026-10-31 | `52f5f60f` | 实际执行 |
| [m9_static_scan.txt](m9_static_scan.txt) | 12 个测试文件 weak_total=0；真实 secret 0；M9/M8/M7/M5 文档均扫描 | 静态 | 2026-10-31 | `52f5f60f` | 实际执行 |
| [m9_evidence_hashes.json](m9_evidence_hashes.json) | 11 个受保护文件与 M9 交付文件字节/SHA256 | 范围 | 2026-10-31 | `52f5f60f` | 实际生成 |
| [m9_link_check_console.txt](m9_link_check_console.txt) | `CHECKED_MARKDOWN=41`、`BROKEN_LINKS=0` | 交付 | 2026-10-31 | `52f5f60f` | 实际执行 |
| [m9_python_compile.txt](m9_python_compile.txt) / [m9_node_syntax.txt](m9_node_syntax.txt) / [m9_powershell_parse.txt](m9_powershell_parse.txt) | Python compileall、Node `--check`、4 个 `.ps1` Parser 全部 exit 0 | 语法 | 2026-10-31 | `52f5f60f` | 实际执行 |
| [m9_secret_scan.txt](m9_secret_scan.txt) | 真实 token 全文扫描 `TOKEN_HITS=0`（不记录 token 值） | 安全 | 2026-10-31 | `52f5f60f` | 实际执行 |

> M9 的 live 六项为 **6 PASS**；上方 M7 的 `m7_acceptance_result.json` 与
> `m7_e2_no_token.txt` 仍保留为 M7 历史状态（PARTIAL / NOT VERIFIED）。
> E1（mock）仍不等于 E2；M9 的 E2 证据是 `m9_e2_three_process.json` 和
> `m9_acceptance_live_result.json`。P3-M8-3（M7 残留弱自比较测试）仍是 M10
> 复核的残留项，不在本索引中伪装为已关闭。

## 8. M3 — 代码与配置变更（非证据）

| 文件 | 变更 | 执行状态 |
|---|---|---|
| `README.md` | 补齐 19 节、状态标记、外部依赖与边界 | 已实测（命令均执行过） |
| `requirements.lock` | 固定 `pylibseekdb==1.4.0.post2`、`PyMySQL==1.2.3` | 已实测（新 venv 安装成功） |
| `pyproject.toml` | 依赖与 README 一致 | 已核对 |
| `.env.example` | 改为 M3 默认；删除过期 Node 22.13 占位 | 已核对 |
| `tests/acceptance/README.md` | 红基线改为历史说明，避免误导当前状态 | 已核对 |
| `scripts/setup.ps1` | 一键初始化，幂等 | 已实测（两次） |
| `scripts/run-demo.ps1` | 本地 + HTTP + 可选 PC | 已实测 |
| `scripts/verify-all.ps1` | 0/PASS、2/PARTIAL、1/FAIL | 已实测 |
| `scripts/reset-demo.ps1` | 只删 `.data` 下演示数据 | 已实测 |
| `scripts/demo_cli.py` | 本地编排 | 已实测 |
| `scripts/context_server.py` | HTTP demo | 已实测 |
| `scripts/m3_powercontext_roundtrip.py` | 三进程 PC；M7 在 E1 mock 下重跑严格断言；真实 E2 仍未验证 | 已实测（E1）；E2 NOT VERIFIED |
| `scripts/verify_all.py` | M3 为 35 项检查；M5 新增 tool-call 检查后 36 项 + 六项矩阵（含从零复现一致性） | 已实测（M5 无 token 时 33 项：32 PASS + 1 NOT VERIFIED） |

## 9. 清理与重复项说明

- **没有删除历史证据**。M0 原文件、M1 文档、M2 全部 JSON/日志/截图仍在；M0 仅新增
  副本。
- `docs/official-six-matrix.md` 是 **M1 历史矩阵**，明确指向当前
  `OFFICIAL_ACCEPTANCE_MATRIX.md`；不是重复的当前结论。
- M2 的 `192.168.253.128:18001` 是当时实际 VM 代理地址，保留在历史证据中；README
  的默认配置改为通用的 `http://127.0.0.1:18000`，不把临时环境写成通用要求。
- `.data/` 下的 `seekdb_m2`、`seekdb_m3`、`m3-repro` 是本地运行数据，不是交付
  证据；交付证据是 `evidence/` 下的 JSON/日志。
- `m3_powercontext/`（当前树）和 `m3_repro/powercontext/`（从零副本）是两次
  独立运行，scope/artifact 不同；两者都保留，不合并成“同一次运行”。

## 10. 未纳入本索引的内容

- 临时 VM 代理脚本 `/dev/shm/pcproxy.py`：网络转发工具，不属于项目交付物；
  M3 结束后停止并删除。
- MiniMax 桌面应用自身缓存、`.data/screens/` 下的运行过程截图：本地运行痕迹；
  可复核的 UI 截图已归档到 `evidence/screens/`。
- 真实 `POWERCONTEXT_ACCESS_TOKEN`：从未写入仓库/证据。