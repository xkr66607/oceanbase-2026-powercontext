# M5 独立复审入口

## 1. 先看什么

1. 本文件；
2. `evidence/M4_FINAL_INDEPENDENT_REVIEW.md` 的 P1-1、P1-2、P2-1、P2-2 原文
   （该文件是 M4 原始报告，**本轮未修改**）；
3. `evidence/M5_COMPLETION_REPORT.md` 的 10 个问答；
4. `evidence/M5_TEST_MATRIX.md` 的 A–E 层级与命令退出码；
5. `evidence/M5_EXECUTION_LOG.md` 的逐项执行记录。

## 2. 当前 Git/范围状态

- 项目：`D:\OceanBase-2026\powercontext-minimax`
- 分支：`minimax/sdd-context`
- HEAD：`52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`（未变）
- 本轮只修改/新增 `minimax/` 下的内容；未执行 `git add` / `commit` / `push` /
  `merge` / `rebase` / `tag`；未切换分支；未提交平台。
- `M4_FINAL_INDEPENDENT_REVIEW.md`、原始 `messages.jsonl`、当前 `metrics.mjs`、两个
  冻结 Node 测试、v1/v2 规格、历史 M3 结果与日志均保持未改写（见
  `evidence/m5_hash_check.json`）。

## 3. 五分钟复跑

在 `minimax/` 下：

```powershell
# A 层：39 tests（原 13 + M5 26；内存适配器，不是真实 SeekDB）
.\.venv-seekdb\Scripts\python.exe -B -m unittest discover -s tests -t . -v

# B/C 层
Set-Location .\examples\target_project
node --test                                  # 10/10
node --test tests\forecast-cost.test.mjs     # 6/6
node --test tests\metrics.test.mjs           # 4/4
Set-Location ..\..

# A–D + 静态；当前无 token，预期 PARTIAL / exit 2
.\.venv-seekdb\Scripts\python.exe -B scripts\verify_all.py --output evidence\m5_acceptance_result.json

# E 层前置检查：当前环境预期 exit 1（token required）
.\.venv-seekdb\Scripts\python.exe -B scripts\m3_powercontext_roundtrip.py init

# 辅助检查
.\.venv-seekdb\Scripts\python.exe -B scripts\check_evidence_links.py
.\.venv-seekdb\Scripts\python.exe -B -m compileall -q context_module scripts tests
```

预期（本轮已实测）：

- Python：`Ran 39 tests ... OK`，exit 0；
- Node：10/6/4，exit 0；
- `verify_all`：33 checks，32 PASS + 1 `NOT VERIFIED`，matrix 5 PASS + 第 5 项
  `NOT VERIFIED`，exit 2；
- `m3_powercontext_roundtrip.py init`：exit 1，`POWERCONTEXT_ACCESS_TOKEN is required`；
- 链接：`BROKEN_LINKS=0`；
- 编译：exit 0。

**不要**把 `evidence/m3_acceptance_result.json` 的 35/35 或
`m3_final_verify_console.txt` 的 35 PASS 当作本轮结果；它们是历史文件，本轮
没有覆盖。本轮的新结果是 `evidence/m5_acceptance_result.json` 和
`m5_verify_console.txt`。

## 4. 有 token 时如何验证 E 层

设置真实服务地址和 token（不要把 token 写入仓库或报告）：

```powershell
$env:POWERCONTEXT_BASE_URL = "http://<实际地址>:18000"
$env:POWERCONTEXT_ACCESS_TOKEN = "<真实 token>"
.\.venv-seekdb\Scripts\python.exe -B scripts\m3_powercontext_roundtrip.py init
.\.venv-seekdb\Scripts\python.exe -B scripts\m3_powercontext_roundtrip.py resume
.\.venv-seekdb\Scripts\python.exe -B scripts\m3_powercontext_roundtrip.py verify

# 全量 36 项（含 PC 的 init/resume/verify/state-reused）
.\.venv-seekdb\Scripts\python.exe -B scripts\verify_all.py --require-powercontext --output evidence\m5_live_acceptance_result.json
```

本轮没有执行上述命令；执行后应检查新的 state 文件中的
`expected_state_two`、`artifact_two_record`、`assertions`（12 项）和真实 GET 的
`content.text`/`content_digest`。不要把历史 scope/artifact 写成新运行结果。

## 5. 四个修复的代码入口

| 修复 | 入口 |
|---|---|
| P1-1 工具计数 | `scripts/evidence_guards.py::summarize_minimax_session`；`scripts/verify_all.py::evidence/minimax-tool-calls` |
| P1-2 artifact GET | `scripts/evidence_guards.py::validate_artifact_readback`；`scripts/m3_powercontext_roundtrip.py::capture_artifact` / `cmd_verify` |
| P2-1 real-diff | `scripts/evidence_guards.py::validate_real_diff_file`；`verify_all.py::evidence/real-diff` |
| P2-2 state restore | `scripts/evidence_guards.py::compare_task_state` / `context_uses_prior_state`；`m3_powercontext_roundtrip.py::state_assertions` |

新增测试：`tests/unit/test_m5_evidence_guards.py`（26 tests；20 条纯负向）。

## 6. 复审时重点质疑

1. 26 条新测试是否真的“负向会失败”，不是只有名字；可逐个看 fixtures 的突变点。
2. `content_digest` 没有自行重算是否合理；看脚本是否记录并比较了真实 GET 值，
   以及完整 `content.text` 是否逐字节比较。
3. `real-diff` 是否拒绝 header-only/字符串 fake/截断/错误目标；当前真实 diff
   6755 bytes，历史 6557 是字符数。
4. 旧 M3 8/8 与新 12 项断言是否被混用；当前报告已明确区分。
5. `verify_all` 的 33 项（无 token）与 36 项（有 token）是否被错误表述成 35/35。
6. 历史文件、M4 报告、`messages.jsonl`、目标源码和测试哈希是否仍一致。

## 7. 预期复审结论

- 若只审代码修复和本地/静态证据：可给 **APPROVE_WITH_E_PENDING**（或等价措辞）；
- 若复审把 E 层真实 API 作为硬性通过条件：当前应为 **CHANGES_REQUIRED /
  NOT VERIFIED**，直到提供 token 并成功执行 12 项严格断言；
- 不应在无 token 情况下给“全部真实 API 通过”或“36/36 PASS”。

本轮停在等待用户授权独立复审及后续 Git 收尾，不自行提交。