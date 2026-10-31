# M5 修复执行日志

> **M7 更正（2026-10-31）**：本文保留为 M5 历史执行记录，不是当前最终结论。
> M5 关于 `git apply` 返回 0 即证明 diff 一致的说法已被证明为**空检查**
> （实际 `Skipped patch` / 0 files changed）；M5 的 state 正向测试也是
> `deepcopy(expected)` 自比较。两处已在 M7 用独立实现修复，见
> [M7_EXECUTION_LOG.md](M7_EXECUTION_LOG.md) 与
> [M7_TEST_MATRIX.md](M7_TEST_MATRIX.md)。下方带 **[M7 更正]** 的行是逐条修正。

- 日期：2026-10-31（Asia/Shanghai）
- 项目：`D:\OceanBase-2026\powercontext-minimax`
- 分支：`minimax/sdd-context`
- 起始/结束 HEAD：`52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`（本轮未执行任何 Git 写操作）
- 执行范围：只修改 `minimax/`；M0/M1/M2/M3 原始结果、`M4_FINAL_INDEPENDENT_REVIEW.md`、
  `messages.jsonl`、`metrics.mjs`、两个冻结测试、v1/v2 规格和全部历史日志均未改写。
- 本轮目标：按 M4 独立审核的 P1-1 → P1-2 → P2-1 → P2-2 顺序实施真实修复，
  不用字符串存在性、非空 id 或旧报告代替验证。

## 0. 开工前状态核对

在工作树实际执行：

```powershell
git rev-parse HEAD
git rev-parse --abbrev-ref HEAD
git status --porcelain=v1 -uall
```

结果：

- HEAD = `52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`，与 M4 审核时一致；
- 分支 = `minimax/sdd-context`；
- 所有变更均位于 `minimax/`，没有分支切换、提交、推送或平台提交；
- 环境：Python `3.12.9`（`minimax\.venv-seekdb`），Node `v24.15.0`，Windows；
- `POWERCONTEXT_BASE_URL`、`POWERCONTEXT_ACCESS_TOKEN` 未配置，`127.0.0.1:18000`
  不可达。因此本轮不能伪造 E 层真实 API PASS；实际状态一律记录为
  `NOT VERIFIED`，历史 M3 证据只作历史证据引用。

## 1. P1-1 — 工具调用统计从原始 JSONL 重算

### 1.1 重新解析，不信任旧报告

使用 `scripts/evidence_guards.py::summarize_minimax_session()` 逐行解析
`evidence/minimax_session/messages.jsonl`（45 行，SHA256
`2E9C3A9F35F3119DED9F8E948C7A9C96E19CB6FDF6519BC97D143B87623425CC`），只统计
assistant 消息 `content[]` 中的 `type == "toolCall"`：

| 口径 | 重算结果 |
|---|---:|
| 原始消息 | 45 |
| assistant 轮次（全部） | 19 |
| 含工具调用的 assistant 轮次 | 18 |
| toolCall parts | 25 |
| `bash` | 15 |
| `read` | 5 |
| `edit` | 3 |
| `glob` | 1 |
| `write` | 1 |
| `edit` 目标：`examples/target_project/src/metrics.mjs` | 2 |
| `edit` 目标：临时 `_spec_spotcheck.mjs` | 1 |
| `write` 目标：同一临时脚本 | 1 |

结论：旧报告把“18 个含工具调用的轮次”写成了“18 条 toolCall”，并把 `edit`
写成 2 次；实际是 **25 个 toolCall parts、18 个含工具调用的轮次、3 次 edit
（目标代码 2 + 临时文件 1）**。目标代码只有 `src/metrics.mjs` 的两处编辑；第
3 次 edit 和第 1 次 write 都只操作被删除的临时脚本，不得算成目标代码修改。

### 1.2 更新的文档

- `evidence/M3_EXECUTION_LOG.md`
- `evidence/M3_OFFICIAL_EVIDENCE_AUDIT.md`
- `evidence/OFFICIAL_ACCEPTANCE_MATRIX.md`
- `evidence/M3_COMPLETION_REPORT.md`
- `evidence/M2_MINIMAX_CODE_SESSION.md`
- `evidence/FINAL_EVIDENCE_INDEX.md`
- `README.md`
- `scripts/verify_all.py`：新增 `evidence/minimax-tool-calls` 检查，直接对上述
  45/18/25、工具分布、目标 edit 2 / 临时 edit 1 做断言；不再只检查消息条数。

### 1.3 交叉验证

```powershell
.\.venv-seekdb\Scripts\python.exe -B -m unittest tests.unit.test_m5_evidence_guards.ToolCallTests -v
# 2 tests OK；真实 fixture 断言 45/18/25 和目标/临时编辑分类
```

`evidence/minimax-tool-calls` 在 M5 验收中为 `PASS`，detail 明确写出
`45 messages; 18 tool turns; 25 parts; ...; edits target=2 temporary=1`。

## 2. P1-2 — artifact GET 真实内容一致性

### 2.1 新增严格比较函数

新增 `scripts/evidence_guards.py`：

- `validate_artifact_readback(record, fetched)`：
  - `artifact_id`、`scope_id`、`family` 真实相等；
  - `revision` 转换为整数后相等；
  - `content.text` 完整字节级字符串相等；
  - `content_payload` 与 GET `content.text` 解析后的 JSON 相等；
  - API 提供 `content_digest` 时与保存/回读记录相等；缺失且未记录时不以“非空”
    代替，必须由完整内容比较提供证据；
  - 返回逐项 `checks` 和 `ok`，任何一项失败整体失败。
- `compare_task_state()`：对 `task_id`、`objective`、`status`、`spec_source_id`、
  `spec_version`、`completed`、`todo`、`verification`（含每一项
  `name/status/command/output_excerpt/recorded_at`）、`changed_files`、
  `context_snapshot` 做完整结构比较。
- `context_uses_prior_state()`：要求第二个任务的 `context_snapshot` 明确包含
  `prior_task_id`、`prior_artifact_id`、`context_used is True`。

`content_digest` 的算法没有可公开复算的定义（历史 M3 证据中
`sha256:8c9041d5…` 不是 `content.text` 的 SHA256），所以没有伪造“重算摘要”
的检查；脚本记录保存后立即 GET 的真实摘要，再在第三进程 GET 时比较该摘要和
完整内容，两者都必须一致。

### 2.2 三进程脚本改动

`scripts/m3_powercontext_roundtrip.py`：

- `init`：保存后立即 GET 回读，写入 `artifact_one_record`（artifact id / scope /
  family / revision / 完整 `content.text` / `content_digest` / save response）和
  `expected_state_one`；断言 `artifact_readback_matches`。
- `resume`：新进程先 `GET/load` 第一个任务，逐字段比较 `expected_state_one`；
  再构造 task-002，保存后立即 GET 回读，写入 `artifact_two_record` 和
  `expected_state_two`；断言 prior state、context prepare、回读和下一个 artifact。
- `verify`：第三进程重新 `load` task-002，真实 GET artifact；执行 12 项断言：
  `second_task_loaded`、`artifact_get_matches`、`state_structurally_preserved`、
  `completed_preserved`、`todo_preserved`、`verification_preserved`、
  `task_id_preserved`、`context_snapshot_preserved`、`context_uses_prior_state`、
  `context_ready`、`context_contains_task_one`、`context_contains_task_two`。
  其中 completed/todo/verification 直接取完整结构比较结果，不再做子串或名称匹配。

### 2.3 真实 API 状态

本轮没有 token：

```powershell
.\.venv-seekdb\Scripts\python.exe -B scripts\m3_powercontext_roundtrip.py init
# EXIT=1；POWERCONTEXT_ACCESS_TOKEN is required
```

`verify_all.py` 的 `powercontext/live-roundtrip` 为 `NOT VERIFIED`，不是 PASS。
M3 历史 `m3_pc_verify.json` 的 8/8 是旧脚本结果；其中原 `artifact_get_matches`
只判断 `bool(saved.get("artifact_two"))`，`completed_preserved` 等只做字符串
匹配。该历史文件保留不动，但不能当成 M5 严格断言的执行结果。

## 3. P2-1 — 真实 diff 检查

### 3.1 实现

`scripts/evidence_guards.py::validate_real_diff_file()` 现在检查：

- diff 文件存在、UTF-8 可解码、非空；
- 只有单文件头，new 侧路径确实指向 `examples/target_project/src/metrics.mjs`；
- 每个 hunk 的 `new` 侧与当前 `src/metrics.mjs` 逐行相等；
- 从 diff 的 old 侧重建 before 源码，并核对：
  - before SHA256 = `23fa4a7e007630a597a099827fcf51bed54c8c4395928fc9b4c228ad732584f9`
  - before bytes = `7303`
  - after SHA256 = `cfe12e3a4745165a191bca54c5dd98da6f711956a92ac721fb5a3fe8adab8c8d`
  - after bytes = `10873`
- 至少有新增 `forecastCost`、至少 2 行新增/1 行删除，拒绝 header-only 或
  只包含字符串的假 diff；
- diff 文件大小使用 `len(path.read_bytes())`，实际为 **6755 bytes**。

历史 M3 结果/控制台中的 `6557 bytes` 是 `len(diff_text)` 的字符数（含 BOM/CRLF
文本解码后的字符数），不是文件字节数；本轮不修改历史输出，M5 新结果使用 6755。

### 3.2 交叉验证

```powershell
git apply --reverse --check --unsafe-paths -- evidence/m2c_metrics.diff
# EXIT=0
# [M7 更正] EXIT=0 不等于补丁被检查：Git 2.54/Windows 实际输出
# "Skipped patch 'D:/OceanBase-2026/.../metrics.mjs'"；--stat 为 0 files changed。
# M7 使用仓库相对路径的 evidence/m7_metrics_roundtrip.diff，并在独立临时副本中
# 前向/反向真实应用，见 evidence/m7_patch_roundtrip_result.json。
```

M5 验收中 `evidence/real-diff` 为 `PASS`，detail 为
`6755 bytes; checks={'diff_exists': True, ... 'new_side_matches_target': True,
'after_hash': True, 'before_hash': True, 'after_bytes': True, 'before_bytes': True}`。

## 4. P2-2 — 结构化状态恢复与负向测试

### 4.1 状态记录与比较

- `init` 保存前生成 `expected_state_one`，并保留 `artifact_one_record`；
- `resume` 保存前生成 `expected_state_two`，并保留 `artifact_two_record`；
- task-002 的 `context_snapshot` 明确为
  `{prior_task_id: task-001, prior_artifact_id: <artifact one>, context_used: true}`；
- 第三进程 `verify` 逐字段比较完整 task state（见 P1-2），item-by-item 比较
  completed/todo/verification，并校验 task id、artifact id、scope、revision、
  content、digest、prior context；
- 任何一项不一致都会进入 `assertions` 的 `False`，脚本返回 1。

### 4.2 新增测试

`tests/unit/test_m5_evidence_guards.py` 共 **26 tests**：

- 正向路径：真实 M3 fixture 的 artifact 回读、**M5 当时的 task state 自比较**
  （[M7 更正] 该断言是 `compare_task_state(expected, deepcopy(expected))` 的
  自比较，不能证明恢复；M7 已在 `test_m7_state_recovery.py` 用独立 expected
  与真实反序列化 fetched 替换）、真实 toolCall 统计、真实 6755-byte diff，
  以及 context prior 的正向分支；其中“无 digest 时回退完整 content”也是正向路径；
- 纯负向测试 20 条：
  - artifact：错误 artifact_id、scope、revision、digest、记录有 digest 但 GET
    缺失、错误 content.text、错误 content payload、非对象响应（8 条）；
  - state：completed/todo/verification/task_id 被篡改（4 条）；
  - JSONL：坏 JSON（1 条）；
  - diff：纯字符串假 diff、错误目标文件、截断 diff、篡改新增行、错误 before
    哈希、错误 after 哈希、空 diff（7 条）。

## 5. 本轮实际命令与退出码

| # | 命令 | 退出码 | 结果 |
|---|---|---:|---|
| 1 | `python -B -m unittest discover -s tests -t . -v` | 0 | `Ran 39 tests ... OK`（原 13 + M5 26） |
| 2 | `node --test`（`examples/target_project`） | 0 | `pass 10 / fail 0` |
| 3 | `node --test tests/forecast-cost.test.mjs` | 0 | `pass 6 / fail 0` |
| 4 | `node --test tests/metrics.test.mjs` | 0 | `pass 4 / fail 0` |
| 5 | `python -B scripts/verify_all.py --output evidence/m5_acceptance_result.json` | 2 | PARTIAL；33 checks = 32 PASS + 1 `NOT VERIFIED`（无 token 的 E 层），matrix 5 PASS + 第 5 项 NV |
| 6 | `python -B scripts/m3_powercontext_roundtrip.py init` | 1 | `POWERCONTEXT_ACCESS_TOKEN is required`；E 层未执行 |
| 7 | `python -B scripts/check_evidence_links.py` | 0 | 31 个 Markdown，`BROKEN_LINKS=0` |
| 8 | `python -B -m compileall -q context_module scripts tests` | 0 | 无输出；全部可编译 |
| 9 | PowerShell `Parser::ParseFile` 检查 4 个 `.ps1` | 0 | 4/4 OK |
| 10 | `git apply --reverse --check --unsafe-paths -- evidence/m2c_metrics.diff` | 0 | **[M7 更正] 无效检查**：实际 `Skipped patch` / 0 files changed；不能说明 diff 与 after 一致 |
| 11 | 受保护文件 SHA256/大小核对 | 0 | 冻结目标、测试、规格、messages、diff、历史 M3 结果全部通过 |
| 12 | 内联静态扫描（9 个测试文件 / 4 个 M5 文档 + README，共 5 个文档） | 0 | 静态标记 0 skip/only/弱断言；实际 secret 0。**[M7 更正]** 静态 0 标记不代表正向测试不是自比较；M5 的自比较已由 M7 真实负向测试补充 |

M5 的 `verify_all` 有 token 时为 36 项（33 + 3 个额外 PowerContext 子检查）；
本轮没有 token，只有 33 项，且第 5 项矩阵为 `NOT VERIFIED`。历史 M3 的 35/35
仍是历史结果，不是本轮重新执行结果。

## 6. 受保护文件核对

`evidence/m5_hash_check.json`（由本轮脚本生成）逐项记录并通过：

| 文件 | 预期/结果 |
|---|---|
| `examples/target_project/src/metrics.mjs` | `cfe12e3a…`，10873 B，OK |
| `forecast-cost.test.mjs` | `094cc34a…`，2834 B，OK |
| `metrics.test.mjs` | `910f6ed7…`，2853 B，OK |
| `specs/v1/forecast-cost.md` | `1f9e2fe2…`，1716 B，OK |
| `specs/v2/forecast-cost.md` | `25aed103…`，3834 B，OK |
| `messages.jsonl` | `2E9C3A9F…`，261186 B，OK |
| `m2c_metrics.diff` | `DAAFAA9F…`，6755 B，OK |
| `m3_acceptance_result.json` | `556B3FCA…`，11018 B，OK（历史文件未动） |
| `m3_final_verify_console.txt` | `FEC0864F…`，2622 B，OK（历史文件未动） |
| `M4_FINAL_INDEPENDENT_REVIEW.md` | 31956 B；mtime `2026-10-31 15:12:26`；原文件未动 |

`M4_FINAL_INDEPENDENT_REVIEW.md` 的当前 SHA256 仅作为快照记录在
`m5_hash_check.json`；未改写其任何字节。

## 7. 范围与停止条件

- 未执行 `git add` / `commit` / `push` / `merge` / `rebase` / `tag`；
- 未切换分支，HEAD 未变；
- 未修改 PowerContext 服务源码、容器或数据库；
- 未修改其他参赛目录；
- 没有为了变绿而删除历史证据、降级断言或把缺失 token 写成 PASS；
- 本轮停止在“修复已实现、本地/静态验证通过、E 层因缺 token 为 NOT VERIFIED”，
  等待用户授权后再进行独立复审和 Git 收尾。