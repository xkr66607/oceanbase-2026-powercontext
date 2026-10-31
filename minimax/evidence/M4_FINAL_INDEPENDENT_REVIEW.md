# M4 最终独立复核报告

- 复核对象：`D:\OceanBase-2026\powercontext-minimax`
- 分支：`minimax/sdd-context`
- HEAD：`52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`
- 复核方式：**只读**。本报告是唯一新增文件；未修改源码、测试、规格、证据或 README。
- 复核时间：2026-10-31 15:06（Asia/Shanghai）
- 复核依据：M0/M1/M2/M3 交付物、官方六项矩阵、MiniMax 原始会话、目标代码 diff、SeekDB/PowerContext 实际证据、README 与一键脚本、M3 35 项结果，以及本次独立重跑。

## 结论摘要

| 项目 | 判定 | 一句话说明 |
|---|---|---|
| A. 代码与测试质量 | **CHANGES_REQUIRED** | 业务实现和 10 个 Node 测试、13 个 Python 测试真实通过；但 PowerContext 的“8/8”和 `real-diff` 检查存在弱断言，必须修正后重跑。 |
| B. 官方六项验收 | **6/6 PASS（实际行为）** | 六项实际行为均达成；第 2、5 项的证据文字/断言实现需修正，不影响本次“实际已发生”的判断。 |
| C. 交付完整性 | **PASS（文件齐全）** | 复核开始时 12 个顶层未跟踪条目、`-uall` 133 个文件全部在 `minimax/` 内；M0–M3 报告、README、脚本、证据索引和 64 个链接均存在（本报告写入后 `-uall` 为 134，仍全部在 `minimax/` 内）。 |
| D. Git 收尾准备 | **NOT READY** | Git 工作树本身没有被修改，但 P1/P2 证据与断言问题未修正，不能进入 add/commit。 |
| F. 最终建议 | **不建议进入 Git 收尾** | 先做 M5 小范围修正与重跑，再由用户授权 Git 操作。 |

**没有发现 P0/阻塞级问题**：目标代码真实存在 `forecastCost` 实现，Node 10/10、Python 13/13 独立通过，SeekDB 和 PowerContext 证据均有实际产物。问题集中在**证据表述和验证断言的严格性**，不是“功能完全造假”。

---

## 0. 复核基线与只读边界

### 0.1 Git 基线（只读）

本次复核前后均执行只读 Git 查询：

```text
git rev-parse HEAD
=> 52f5f60f08cf7eeda54abcb63cd60d0ca14a2816

git rev-parse --abbrev-ref HEAD
=> minimax/sdd-context

git status --porcelain=v1
=> 12 个顶层条目，全部为 ?? minimax/...

git status --porcelain=v1 -uall
=> 133 个未跟踪文件；0 个位于 minimax/ 之外
```

没有执行 `git add`、`git commit`、`git push`、`git merge`、`git rebase` 或 `git tag`。`git diff`/`git diff --cached` 没有已跟踪文件的修改；133 个未跟踪文件全部是本项目交付范围。

### 0.2 本次新增文件

本报告：

```text
minimax/evidence/M4_FINAL_INDEPENDENT_REVIEW.md
```

它位于既有 `minimax/evidence/` 未跟踪目录内，不会新增 `minimax/` 之外的 Git 条目。因此顶层 `git status` 仍显示原有 12 个条目；`-uall` 会显示 134 个文件（原 133 + 本报告）。

### 0.3 未重新执行完整 `verify_all.py` 的原因

`scripts/verify_all.py` 的 `test_demo()` 会在 `minimax/.data/` 下创建临时 SeekDB 目录（`tempfile.mkdtemp(prefix="m3-verify-", dir=ROOT / ".data")`），并会写入新的验收 JSON。本次要求“全程只读”，且 PowerContext 是外部服务、当前未配置 `POWERCONTEXT_ACCESS_TOKEN`，因此：

- **没有重新执行完整 35 项 `verify-all`**；
- 对其 35 项结果、结果文件、PowerContext/SeekDB 证据做静态核对；
- 对不依赖外部服务的 Python/Node/语法/哈希检查做了独立重跑。

因此，本报告中的“35/35”是**对既有 M3 证据的复核结论**，不是本次新的完整 35 项运行结果。完整重跑明确记为 **NOT VERIFIED（本次未重跑）**，见 §9.2。

---

## A. 代码与测试质量：CHANGES_REQUIRED

### A.1 独立重跑结果（真实通过）

| 命令 | 结果 | 说明 |
|---|---|---|
| `.\.venv-seekdb\Scripts\python.exe -B -m unittest discover -s tests -t . -v` | `Ran 13 tests ... OK`，exit 0 | 13 个 Python 测试 |
| `node --test`（`examples/target_project`） | `tests 10 / pass 10 / fail 0`，exit 0 | 目标 6 + 回归 4 |
| `node --test tests/forecast-cost.test.mjs` | `tests 6 / pass 6 / fail 0`，exit 0 | 目标测试 |
| `node --test tests/metrics.test.mjs` | `tests 4 / pass 4 / fail 0`，exit 0 | 既有回归测试 |

目标代码与测试哈希均与 M3 证据一致：

```text
examples/target_project/src/metrics.mjs                 10873 B  cfe12e3a4745165a191bca54c5dd98da6f711956a92ac721fb5a3fe8adab8c8d
examples/target_project/tests/forecast-cost.test.mjs     2834 B  094cc34ac86d191f54f25796b2b9e2057754244b1d79d7716ae614ff707eeb45
examples/target_project/tests/metrics.test.mjs           2853 B  910f6ed7eeecfe380ad171c4decd59c81be9ff9cf93149dca6e7701cdaa68b43
specs/v1/forecast-cost.md                                1716 B  1f9e2fe2d8019b655f2e696619b09a61ba2af8a50a422c644171295ec639fa0a
specs/v2/forecast-cost.md                                3834 B  25aed103375a1664d0f811906537681cb1f556a096009c33b27fe8a1a85630b6
```

`minimax/evidence/m2c_test_integrity.json` 的扫描结果与代码一致：目标测试 6 个 test declaration、30 个 assert；回归测试 4 个、13 个 assert；`skip=0`、`only=0`、`todo=0`。测试不是空断言或 `assert.ok(true)`。

业务实现也确实是真实分支逻辑，而不是只让测试变绿：

- `forecastCost()` 在 `examples/target_project/src/metrics.mjs` 中实现了 tariff/model 不匹配、无可用 usage、完整/部分覆盖、plannedCalls 非法、`NOT VERIFIED`、`lowerBound` 等分支；
- 目标测试验证了精确值 `0.0021`、部分覆盖 `0.0028`、`value: null`、`INVALID`、`TARIFF_MODEL_MISMATCH`；
- 回归测试验证 nearest-rank、usage 缺口、`NOT COMPARABLE`、Beijing 时段计费和 reasoning token 不重复计费。

### A.2 代码/测试质量缺陷

#### A-缺陷 1（P1）：PowerContext 的 `artifact_get_matches` 不是真正比对

文件：`scripts/m3_powercontext_roundtrip.py:248-253`

```python
"assertions": {
    "second_task_loaded": second.task_id == saved["task_two"],
    "artifact_get_matches": bool(saved.get("artifact_two")),
    "completed_preserved": any("Reloaded prior state" in item for item in second.completed),
    "todo_preserved": any("next task context" in item for item in second.todo),
    "verification_preserved": any(v.name == "prior-state-reloaded" for v in second.verification),
    ...
}
```

`artifact_get_matches` 只判断 `saved["artifact_two"]` 是**非空字符串**，没有比较：

- `artifact["artifact_id"]` 是否等于 `saved["artifact_two"]`；
- `artifact["content_digest"]` 是否等于保存时的摘要；
- `artifact["content"]` 是否确实是目标任务状态。

实际证据 `evidence/m3_powercontext/m3_pc_verify.json` 中：

```text
second_artifact = art_aede4750425f4b088c2ebe817cbf9438
artifact_get.artifact_id = art_aede4750425f4b088c2ebe817cbf9438
```

所以本次实际 GET 确实匹配，PowerContext 行为没有失败；但**测试本身**即使 GET 返回别的 artifact，也仍会输出 `artifact_get_matches=true`。这违反“测试通过必须证明真实行为”的要求。`completed_preserved`、`todo_preserved`、`verification_preserved` 也仅检查一个子串/名称，不是完整集合相等。

此外，`m3_repro/powercontext/m3_pc_verify.json` 同样只是 8 个布尔值，不能仅凭“8/8 true”证明每个字段完整恢复。

**修正要求**：把 `artifact_get_matches` 改为真正的 ID/摘要/内容比较；把三个 preserved 断言改为与保存状态逐字段比较；重新执行 init/resume/verify，更新 M3 证据与 hash。该修正不影响目标代码，属于验证脚本修正。

#### A-缺陷 2（P1）：MiniMax 会话的工具调用数量被文档写错

原始 `evidence/minimax_session/messages.jsonl`（45 条消息，SHA256 `2E9C3A9F35F3119DED9F8E948C7A9C96E19CB6FDF6519BC97D143B87623425CC`）实际解析结果：

```text
assistant 消息（含工具调用）: 18
toolCall parts: 25
  bash: 15
  read: 5
  edit: 3
  glob: 1
  write: 1
```

其中 **3 次 edit**：

1. `metrics.mjs` 的 `usableUsage`/`rowCost`/`roundMoney` 重构；
2. `metrics.mjs` 的 `forecastCost` 新增；
3. `C:\Users\...\minimax\sessions\...\workspace\_spec_spotcheck.mjs` 的临时 spot-check 脚本修改；该脚本后来被 `mavis-trash` 移入回收站，未进入交付树。

因此可以确认：**目标交付文件 `metrics.mjs` 只有 2 次 MiniMax edit，测试文件未被修改**；但“总共只有 2 次原生 edit”是不准确的。原始会话有 25 个 toolCall，不是 18 个。以下文档的表述需要修正：

- `evidence/M3_COMPLETION_REPORT.md:29`：`2 次原生 edit`；
- `evidence/M3_COMPLETION_REPORT.md:75`：`含 18 条 toolCall`；
- `evidence/M3_COMPLETION_REPORT.md:77`：`2 次 edit，只改 src/metrics.mjs`；
- `evidence/M3_EXECUTION_LOG.md:55`：`原生 edit 2 次，均落在 src/metrics.mjs`；
- `evidence/M3_OFFICIAL_EVIDENCE_AUDIT.md:20`：`两次原生 edit`；
- `evidence/M3_OFFICIAL_EVIDENCE_AUDIT.md:39`：`原生 edit 2 次`；
- `evidence/OFFICIAL_ACCEPTANCE_MATRIX.md:16`：`two successful edit calls`；
- `evidence/FINAL_EVIDENCE_INDEX.md:60`：`18 条 toolCall`；
- `evidence/M2_MINIMAX_CODE_SESSION.md:204`：`原生工具调用记录：18 条`。

正确表述应为：**45 条消息、18 个含 toolCall 的 assistant 轮次、25 个 toolCall parts；3 次 edit，其中 2 次目标代码 edit、1 次临时 spot-check edit；目标代码仅 `metrics.mjs` 变化。**

这不改变 DeepSeek/MiniMax 的归属结论：3 次 edit 都来自 MiniMax 会话，未发现 DeepSeek 对目标源码的 edit/write。

#### A-缺陷 3（P2）：`verify_all.py` 的 `real-diff` 检查过弱，且字节数单位错误

文件：`scripts/verify_all.py:233-234`

```python
diff = (EVIDENCE / "m2c_metrics.diff").read_text(encoding="utf-8")
rec.ok("evidence/real-diff", "forecastCost" in diff and "metrics.mjs" in diff, f"{len(diff)} bytes")
```

问题：

1. 只要 diff 里出现两个字符串就算通过，不校验 diff 是否可应用到目标文件、是否包含正确的 before/after hash、是否真的只涉及目标文件。
2. `len(diff)` 是**字符数**，不是字节数；`m2c_metrics.diff` 实际为 **6755 bytes**，而 M3 结果和控制台显示 **6557 bytes**（`m3_acceptance_result.json:265`、`m3_final_verify_console.txt:18`）。虽然本次 `git apply --reverse --check` 对当前 `metrics.mjs` 返回 0，说明当前文件与 diff 的 after 侧一致，但现有检查本身无法证明这一点。

修正要求：使用 `sha256` 或 `git apply --reverse --check` 校验 diff；至少用 `len(diff.encode("utf-8"))` 计算字节数，并在证据中记录真实字节数。

#### A-缺陷 4（P2）：Python 单元/集成测试主要使用内存实现

`tests/unit` 与 `tests/integration` 使用 `InMemorySpecStore`、`InMemorySourceIndex`、`InMemoryTaskStateStore`，并没有在 Python 测试中直接访问真实 SeekDB 或 PowerContext。真实 SeekDB 行为由 `m3_demo`/`lib.demo_sequence` 的四项检查覆盖，这是可以接受的补充，但文档不应把 13 个 Python 测试描述成“真实数据库/HTTP 集成测试”。

建议在 `M3_COMPLETION_REPORT` 或 README 中明确：

- Python 测试是 transport-neutral/内存适配器测试；
- 真实 SeekDB 由 `seekdb/*` 四项检查验证；
- 真实 PowerContext 由三进程脚本验证。

这不是功能失败，而是测试范围表述问题。

### A.3 A 栏判定

**CHANGES_REQUIRED。** 代码实现和业务测试总体真实、可运行；但至少 `artifact_get_matches`（P1）和 `real-diff`（P2）是“通过但未严格验证行为”的检查，且 P1 的工具调用计数错误已经进入官方证据。修正范围小，不需要改目标业务代码。

---

## B. 官方六项验收逐项判定

判据来自 `M3_OFFICIAL_EVIDENCE_AUDIT.md` 和 `m3_acceptance_result.json`，并结合本次原始文件读取；不是复述 M3 报告。

| 序号 | 验收项 | 判定 | 实际证据与边界 |
|---|---|---|---|
| 1 | 能够运行：初始化、启动并执行验证样例 | **PASS** | `evidence/m3_repro/01-setup-console.txt` 有 `SETUP PASS`；`02-run-demo-console.txt` 有 `DEMO PASS`；`03-verify-all-console.txt` 为 `OVERALL=PASS`；`m3_repro/m3_acceptance_result.json` 34/34 PASS；独立重跑 Python 13/13、Node 10/10。边界：这是隔离本地目录 + 新 venv + 新 SeekDB 目录，不是 Docker/干净虚拟机。 |
| 2 | MiniMax 实际参与：有本次任务、上下文和实际代码修改记录 | **PASS（证据文字需修正）** | 原始 `messages.jsonl` 中 45 条消息、provider `minimax`、model `MiniMax-M3.1-Flash`、API `anthropic-messages`；2 次目标代码 edit 确由 MiniMax 的 `edit` 完成；目标代码从 `23FA...` 变为 `CFE...`。边界：文档称“2 次 edit/18 条 toolCall”不准确，实际 3 次 edit/25 个 toolCall parts；不改变“MiniMax 实际参与”的结论，但官方矩阵第 16 行的“two successful edit calls”必须修正。 |
| 3 | 上下文正确：v1/v2、代码、测试、任务状态 | **PASS** | `m3_demo_run.json` 的 `v1_context_uses_v1=true`、`v2_context_uses_v2=true`、`v2_only_retrieval=true`、`code_evidence_present=true`、`test_evidence_present=true`；`context_builder.py` 在缺 spec/code/test 时抛 `SpecNotFound`/`ContextIncomplete`；`trace` 同时含 spec 版本、代码候选、测试候选、`task_state_loaded` 和 `boundary`。 |
| 4 | 数据库实际参与：SeekDB 实际存储/检索 | **PASS** | `pylibseekdb 1.4.0.post2`；`SELECT VERSION()` 为 `5.7.25-OceanBase seekdb-v1.4.0.0`；表 `mm_spec_sources`/`mm_spec_versions`/`mm_spec_chunks`/`mm_evidence`/`mm_retrieval_trace` 实际存在；`m3_acceptance_result` 的 `seekdb/actual-query` 返回真实余弦距离 `[0.487053, 0.501316, 0.508576]`；v2-only 检索 3 行。 |
| 5 | 状态能够复用：保存 → 重启/新进程 → 读取 → 下一任务使用 | **PASS（断言实现需加固）** | 3 个独立 PID：`13272`（init）、`17800`（resume）、`36920`（verify）；新 scope `scp_245h3ynqgtc8cv5przp3pt7rnm`；artifact `art_87e618efa5bc45a39fdf516a62bf133f` → `art_aede4750425f4b088c2ebe817cbf9438`；实际 GET 返回的 `artifact_id` 与保存值一致；`m3_repro` 另一新 scope 为 `scp_1fgn1dr4nfa5xn353j3zw1fn9t`（见 `evidence/m3_repro/powercontext/m3_pc_verify.json`），同样为 3 个新 PID。边界：`artifact_get_matches` 代码只检查非空 ID，见 A-缺陷 1；这是“实际行为通过、断言不够严格”，不是本次实际失败。 |
| 6 | 代码修改有效：目标测试 + 回归测试 | **PASS** | 目标测试 6/6、回归测试 4/4、全量 10/10，本次独立重跑均 exit 0；代码行数 279，`forecastCost` 的 R1–R7 等真实分支存在；回归测试覆盖 `estimateCost`、分布、比较和 Beijing 计费。历史红基线是 6 failed/4 passed/exit 1，见 §8 第 6 项。 |

### B 栏总判定

**6/6 PASS（实际行为层面），0 项 BLOCKED。** 但第 2 项的官方证据文字有两处可复核的反例，第 5 项的 8/8 断言不够严格。它们不把“实际已发生的行为”变成 FAIL，但足以阻止在修正前进入 Git 收尾。

---

## C. 交付完整性：PASS

按“是否缺少交付物”的口径，**PASS**。本次实际核对：

- `git status --porcelain=v1`：复核开始时 12 个顶层条目，全部 `?? minimax/...`；`-uall` 复核开始时 133 个文件，0 个在 `minimax/` 外；本报告写入后为 134 个，仍全部在 `minimax/` 内。
- 未发现 `__pycache__`、`.venv`、`.data` 被错误纳入未跟踪文件集合（`__pycache__` 为 gitignored，`.data`/`.venv` 被 `.gitignore` 排除）。
- M0：`evidence/m0/MINIMAX_M0_AUDIT_REPORT.md`；
- M1：根目录 `M1_COMPLETION_REPORT.md` 及 `evidence/m0/` 镜像；
- M2：`evidence/M2_COMPLETION_REPORT.md`、`M2_EXECUTION_LOG.md`、`M2_MINIMAX_CODE_SESSION.md`、`M2_POWERCONTEXT_EVIDENCE.md`、`M2_SEEKDB_EVIDENCE.md`、`M2_TEST_RESULTS.md`；
- M3：`M3_COMPLETION_REPORT.md`、`M3_EXECUTION_LOG.md`、`M3_OFFICIAL_EVIDENCE_AUDIT.md`、`m3_acceptance_result.json`、`m3_final_verify_console.txt`、`m3_repro/`、`m3_powercontext/`、`m3_demo_*`；
- README：`README.md` 共 592 行、22 个 `##` 标题（§0–§21）；本次检查的 11 个链接全部存在；
- 证据索引：`FINAL_EVIDENCE_INDEX.md` 64 个链接全部存在；
- 一键脚本：`setup.ps1`、`run-demo.ps1`、`verify-all.ps1`、`reset-demo.ps1` 均通过 PowerShell 语法解析；
- 36 个交付 Python 文件通过 `compile()`；3 个 `.mjs` 通过 `node --check`。

**C 栏 PASS 只表示“没有缺文件”**，不表示证据表述和断言严格性已经合格；后者见 A、E、D。

---

## D. Git 收尾准备：NOT READY

Git 工作树本身是干净的（没有已跟踪文件的修改、没有 staged 内容），但内容层面**不应进入 add/commit**：

1. P1-1（工具调用计数/官方矩阵表述）必须修正；否则 `OFFICIAL_ACCEPTANCE_MATRIX.md:16` 与原始 JSONL 直接矛盾。
2. P1-2（`artifact_get_matches` 弱断言）必须修正并重跑 PowerContext 三进程；否则“8/8”不能作为严格验证结论。
3. P2-1（`real-diff` 子串检查、6557/6755 字节错误）必须修正；否则 35 项中的该项是“字符串存在”而非“diff 可应用”。
4. 上述修正会改变 `M3_COMPLETION_REPORT`/`M3_EXECUTION_LOG`/`M3_OFFICIAL_EVIDENCE_AUDIT`/`FINAL_EVIDENCE_INDEX`/`m3_acceptance_result.json`/`m3_final_verify_console.txt` 的内容或 hash，必须重新生成 M3 证据并做 M5 独立复核。

因此：

```text
HEAD = 52f5f60f08cf7eeda54abcb63cd60d0ca14a2816
branch = minimax/sdd-context
Git 操作 = 未执行
准备状态 = NOT READY
```

---

## E. 问题清单（按严重度）

### P1-1（高）：官方证据把 3 次 edit / 25 个 toolCall 写成 2 次 edit / 18 个 toolCall

- **实际**：`messages.jsonl` 45 条消息；18 个含 toolCall 的 assistant 轮次；25 个 toolCall parts（bash 15、read 5、edit 3、glob 1、write 1）；3 次 edit 中 2 次目标代码、1 次临时 spot-check。
- **文档**：`M3_COMPLETION_REPORT.md:29,75,77`、`M3_EXECUTION_LOG.md:55`、`M3_OFFICIAL_EVIDENCE_AUDIT.md:20,39`、`OFFICIAL_ACCEPTANCE_MATRIX.md:16`、`FINAL_EVIDENCE_INDEX.md:60`、`M2_MINIMAX_CODE_SESSION.md:204`。
- **影响**：官方六项第 2 项的证据文字与原始证据不一致；不改变目标代码只改 `metrics.mjs` 的事实，也不改变 MiniMax 归属，但会削弱审计可信度。
- **修正**：统一改为“45 条消息、18 个含 toolCall 的 assistant 轮次、25 个 toolCall parts；3 次 edit（2 目标 + 1 临时），目标代码仅 `metrics.mjs` 变化”；在 `verify_all.py` 增加对 raw JSONL 的 toolCall/edit 计数检查。
- **验证**：从 `m2c_session_summary.json` 的 `tool_calls` 条目逐项计数，并与 `messages.jsonl` 的 `toolCall` parts 对齐。

### P1-2（高）：`artifact_get_matches` 只验证“非空 ID”

- **文件/行**：`scripts/m3_powercontext_roundtrip.py:250`。
- **实际证据**：`m3_pc_verify.json` 的 `artifact_get.artifact_id` 确实等于 `second_artifact`（`art_aede...`），所以不是实际服务失败。
- **影响**：如果 GET 返回其他 artifact，当前断言仍为 true；`8/8` 不能严格证明 GET 内容匹配。
- **修正**：比较 `artifact["artifact_id"] == saved["artifact_two"]`，并比较 `content_digest`/`content`；`completed_preserved`/`todo_preserved`/`verification_preserved` 改为全量字段相等。
- **验证**：重新执行 `init`/`resume`/`verify`，更新 `evidence/m3_powercontext/*.json` 与 `m3_repro/powercontext/*.json`。

### P2-1（中）：`real-diff` 只做子串检查，且把字符数标成 bytes

- **文件/行**：`scripts/verify_all.py:233-234`；结果 `m3_acceptance_result.json:265`；控制台 `m3_final_verify_console.txt:18`。
- **实际**：`m2c_metrics.diff` = **6755 bytes**；结果写 **6557 bytes**（`len(str)` 字符数）。
- **影响**：不能证明 diff 可应用、只涉及目标文件、before/after 与 hash 一致；字节数也不可信。
- **修正**：`len(diff.encode("utf-8"))`；用 `git apply --reverse --check` 或 `hashlib` 校验；记录真实字节数和 diff hash。

### P2-2（中）：PowerContext 其余断言只做“存在性”检查

- `completed_preserved` 只要求 `"Reloaded prior state"` 子串；
- `todo_preserved` 只要求 `"next task context"` 子串；
- `verification_preserved` 只要求一个 `name == "prior-state-reloaded"`；
- 没有比较完整 completed/todo/verification 集合。
- **影响**：状态字段部分丢失时仍可能得到 8/8；当前实际 `m3_pc_verify.json` 的 `loaded_state` 看起来完整，但断言本身不充分。
- **修正**：与 init 时保存的 `state` 做集合/列表相等比较。

### P2-3（中）：Python 测试是内存适配器测试，不是真实 SeekDB/PowerContext 集成测试

- `tests/unit`、`tests/integration` 使用 `InMemory*`。
- 真实 SeekDB 行为由 `m3_demo`/`lib.demo_sequence` 覆盖；真实 PowerContext 由三进程脚本覆盖。
- **影响**：不构成功能失败；但文档中“13 个 Python 测试”容易被误读为真实数据库/HTTP 集成。README/报告应明确测试层级。

### P3-1（低）：证据中含本地用户名、绝对路径和 VM 内网 IP

- 命中 19 处：`C:\Users\谢开然\...`、`192.168.253.128` 等；主要在 `messages.jsonl`、`minimax_session/manifest.json`、M0/M2 历史文档。
- 未发现真实 API key/token/password；19 处是本地路径和个人环境标识，不是凭据。
- 建议公开提交前脱敏为 `<user>`/`<vm-host>`；M2 历史证据保留时至少加“historical”标注。

### P3-2（低）：`docs/official-six-matrix.md:35` 使用绝对 Python 路径

- 命令为 `C:\Users\谢开然\AppData\Local\Programs\Python\Python312\python.exe ...`，不是可移植的一键命令。
- 建议改为 `.\scripts\setup.ps1` + `.\.venv\Scripts\python.exe -B -m unittest ...`。

### P3-3（低）：35 项中的 `format/utf8` 只检查 10 个文件

- `verify_all.py` 的 UTF-8 检查范围是 README、requirements、scripts 共 10 个文件，不是全部证据/文档。
- 本次独立扫描 123 个文本文件，0 个非法 UTF-8、0 个 BOM；所以**本次没有发现编码问题**，但 35 项检查的覆盖范围应在文档中写明或扩大。

---

## F. 最终是否建议进入 Git 收尾

**不建议现在进入 Git 收尾。**

建议的 M5 顺序（仅供用户授权后执行）：

1. 修正 P1-1 文档计数与官方矩阵文字；
2. 修正 P1-2 的 artifact 断言，重新跑 PowerContext 三进程；
3. 修正 P2-1 的 `real-diff` 检查和字节数；
4. 用真实的 25 toolCall/3 edit 计数重生成 `M3_OFFICIAL_EVIDENCE_AUDIT`、`m3_acceptance_result.json`、`m3_final_verify_console.txt`；
5. 重新执行 35 项 `verify-all -RequirePowerContext`（需要外部 PowerContext token），并更新 hash；
6. 由独立复核确认后，再由用户授权执行 Git 收尾。

在用户授权前，本报告不执行任何 Git 操作，也不再修改其他文件。

---

## 8. 用户指定 8 项专项核查

### 8.1 证据与实际源码是否错位

**是，存在两处“文档/断言与实际不一致”，但不是目标代码行为造假。**

- 实际目标代码 hash `cfe12e...`、目标测试 `094cc34a...`、回归测试 `910f6ed7...`、spec v1/v2 hash 均与证据一致。
- 实际会话为 25 toolCalls/3 edits；文档写 2 edits/18 toolCalls，见 P1-1。
- 实际 PowerContext `artifact_get.artifact_id` 与保存值一致；但断言语义只检查非空，见 P1-2。
- `m2c_metrics.diff` 实际 6755 bytes；结果写 6557 bytes，见 P2-1。

目标 delivered 代码没有发现“证据指向另一个源码”的情况。`git apply --reverse --check` 对当前 `metrics.mjs` 返回 0，说明当前文件与 diff 的 after 侧一致。

### 8.2 是否“测试通过但没有真实业务行为”

**部分是，但不是全部。**

- Node 10 个测试、Python 13 个测试都是真实断言，业务实现 `forecastCost` 有完整分支，不是空壳。
- 但 `artifact_get_matches` 是“非空 ID”检查；`completed_preserved` 等是子串/名称存在性检查；`real-diff` 是两个子串检查。这些是**弱断言**，可能使“通过”大于实际证明范围。
- 未发现 `test.skip`、`.only`、`todo`、`assert.ok(true)`、`assert.equal(true,true)` 或修改测试 hash 的情况。

### 8.3 是否缺少运行时依赖/配置

**没有发现当前已验证路径缺少依赖。**

- `requirements.lock`：`pylibseekdb==1.4.0.post2`、`PyMySQL==1.2.3`；`pip check` 在 M3 结果中通过。
- `.env.example` 的 `POWERCONTEXT_ACCESS_TOKEN=` 为空，未提交真实 token；PowerContext 是外部可选服务，README 已明确。
- `setup.ps1` 需要 Python 3.12、Node ≥20、可访问 PyPI；README 有环境要求。
- 没有 Docker 依赖；SeekDB 是嵌入式 `pylibseekdb`，不是服务。
- 真实 PowerContext 未配置时，`verify-all.ps1` 返回 PARTIAL/2，不会伪造 PASS。

### 8.4 是否含真实密钥/访问令牌/敏感信息

**未发现真实凭据；发现本地个人路径/VM 内网地址，建议脱敏。**

- 对交付范围扫描 `sk-...`、`Bearer ...`、`POWERCONTEXT_ACCESS_TOKEN=...`、`api_key/password/secret=...`、`PRIVATE KEY` 等模式：0 个真实值。
- `.env.example` 的 token 为空。
- `minimax_session` 和 M0/M2 历史文档含 `C:\Users\谢开然\...`、`192.168.253.128`；属个人信息/内网地址，不是 API key。见 P3-1。
- 截图含 MiniMax UI 的用户名/项目名；公开提交前应评估是否需要裁剪。

### 8.5 是否存在“Docker 干净机器”虚假声明

**没有。** README 明确写的是“没有 Docker clean-machine 测试”“M3-E 是独立目录 + 新 venv + 新 SeekDB 数据目录的本地干净副本，不是容器/干净虚拟机”（`README.md:19,31-32,554-555`）。本次没有 Docker 可用，也没有发现把本地隔离副本冒充 Docker 的表述。

### 8.6 历史红基线是否被描述成“当前可重放”

**没有。** README 明确说明当前 `metrics.mjs` 已实现 `forecastCost`，直接运行只会得到绿色；红基线是改前会话记录，不能在不回退代码的情况下重放（`README.md:28-30,561-562`）。`m2c_red_baseline_session.txt` 的实际内容是 `tests 10 / pass 4 / fail 6 / exit 1`，与历史描述一致；本次当前测试是 10/10 绿。

### 8.7 是否把 DeepSeek 工作错误归因给 MiniMax

**没有发现。**

- `messages.jsonl` 中 2 次目标代码 edit 都是 MiniMax 的 `edit` toolCall；
- 第 3 次 edit 是 MiniMax 的临时 `_spec_spotcheck.mjs`，已删除；
- 没有发现 DeepSeek 对 `src/metrics.mjs` 的 edit/write；
- 目标代码从 `23FA...` 到 `CFE...` 的变化、目标测试 hash、回归测试 hash 都与原始会话证据一致。

需要强调的是：**“2 次目标 edit”是真的；错误只是把“总 edit 次数”写成 2。** 这个区别不应被误读为 DeepSeek 代改。

### 8.8 是否缺少 M3 交付物

**没有发现缺失。**

- M3 报告、执行日志、官方证据审计、最终 35 项结果、最终控制台、repro 证据、PowerContext 证据、截图、脚本和 README 均存在；
- `FINAL_EVIDENCE_INDEX.md` 的 64 个链接全部可解析；
- `git status -uall` 复核开始时的 133 个文件均在 `minimax/` 内；本报告写入后为 134 个，仍全部在 `minimax/` 内；
- 没有 `.data`、`.venv` 或 `__pycache__` 被错误纳入交付。

---

## 9. 关键证据与 hash 索引

| 证据 | 值 |
|---|---|
| HEAD / branch | `52f5f60f08cf7eeda54abcb63cd60d0ca14a2816` / `minimax/sdd-context` |
| 未跟踪文件 | 复核开始时：12 个顶层条目；`-uall` 133 个；0 个在 `minimax/` 外。本报告写入后：`-uall` 134 个，仍全部在 `minimax/` 内 |
| `m3_acceptance_result.json` | 35 checks / 35 PASS / 0 FAIL / 0 NOT VERIFIED；`overall=PASS`，`exit=0`；SHA256 `556B3FCACD1EEC2DA68BF2EBB406E9E52D355477170A66C0787BA34A26013846` |
| `m3_final_verify_console.txt` | 35 个 `[PASS]`，0 `[FAIL]`，0 `[NOT VERIFIED]`；SHA256 `FEC0864F9B4B546140378139099E18728DE72569E0DCFA96CEF22529DA3BAF43` |
| `messages.jsonl` | 45 条消息；261186 B；SHA256 `2E9C3A9F35F3119DED9F8E948C7A9C96E19CB6FDF6519BC97D143B87623425CC` |
| `m2c_session_summary.json` | 31856 B；SHA256 `542FF583A96AEDCABF85456F8AFB5A7055A077B42412DA9B3FF76A0E8A635AD2` |
| `m2c_metrics.diff` | 6755 B；SHA256 `DAAFAA9F8214ED65F4ABACBA1C6FE00D9554CC51117270B94B77CDCA746FC724` |
| 目标代码 | 10873 B；SHA256 `cfe12e3a4745165a191bca54c5dd98da6f711956a92ac721fb5a3fe8adab8c8d` |
| 目标测试 | 2834 B；SHA256 `094cc34ac86d191f54f25796b2b9e2057754244b1d79d7716ae614ff707eeb45` |
| 回归测试 | 2853 B；SHA256 `910f6ed7eeecfe380ad171c4decd59c81be9ff9cf93149dca6e7701cdaa68b43` |
| `m3_pc_verify.json` | 12838 B；SHA256 `88256696E4F798A241684BD07DAAC76B3EA607289FBF589BDA6C076DEF488CD7`；3 PID `13272/17800/36920` |
| M3 repro | 34/34 PASS；clean-tree `04-clean-tree-partial.json` 31 PASS + 1 NOT VERIFIED（PowerContext 未配置），exit 2 |
| README | 592 行，22 个 `##` 标题，11 个链接全部存在；SHA256 `9C572352321C9E8FB2A260EAE2DB5E7E8C063E71DB45EDD0D3BA562E2B3EB361` |

### 9.1 M3 最终 35 项结果的实际状态

- `m3_acceptance_result.json`：35/35 PASS；
- `m3_final_verify_console.txt`：35 个 `[PASS]`；
- 但其中至少 3 项的严格性不足：`evidence/minimax-messages`（只看 45 条和模型）、`evidence/real-diff`（子串/字符数）、`powercontext/state-reused`（复制 8 个布尔值，其中一个只检查非空 ID）。
- 因此 **35/35 是 M3 生成的既有结果，不等于 35 项都达到“严格独立验证”的标准**；这也是 A 栏 CHANGES_REQUIRED 的核心原因。

### 9.2 本次独立重跑（只读）与未重跑项

**已重跑：**

```text
.\.venv-seekdb\Scripts\python.exe -B -m unittest discover -s tests -t . -v
=> Ran 13 tests ... OK，exit 0

node --test
=> tests 10 / pass 10 / fail 0，exit 0

node --test tests/forecast-cost.test.mjs
=> tests 6 / pass 6 / fail 0，exit 0

node --test tests/metrics.test.mjs
=> tests 4 / pass 4 / fail 0，exit 0

36 个交付 .py 文件：compile() 通过
3 个 .mjs：node --check 通过
4 个 .ps1：PowerShell Parser 通过
```

**未重跑，明确记为 NOT VERIFIED：**

- 完整 35 项 `verify_all.py`：会写 `minimax/.data/m3-verify-*` 临时 SeekDB，且需要真实 PowerContext 环境；本次只读且未配置 PC，故未执行完整重跑。
- 真实 PowerContext 三进程：本次没有服务访问/重建 scope，未重新执行；只静态核对 `m3_powercontext/*.json` 和 `m3_repro/powercontext/*.json`。
- 完整 Docker/干净虚拟机：没有 Docker，也无干净 VM；README 已明确不宣称。

---

## 10. 限制与最终立场

1. 本报告没有重新创建 PowerContext scope，也没有重启/迁移任何外部服务；PowerContext 的真实行为依据是 M3 留存的 3 进程证据和 `m3_pc_verify.json` 的 `artifact_get` 内容。
2. 本报告没有执行完整 35 项 `verify_all.py`，因为该命令会写入临时数据目录，且当前缺少外部 PowerContext 配置；这是明确记录的 NOT VERIFIED，不是 PASS。
3. 本报告没有修改任何 M0–M3 文件；唯一新增的是本文件。
4. 目标代码、目标测试、回归测试和 spec 的 hash 与 M3 证据一致；Node/Python 测试真实通过。
5. 但官方证据文字存在 P1 级计数错误，PowerContext 断言存在 P1 级弱验证；因此 **A = CHANGES_REQUIRED，C = PASS（文件齐全），D = NOT READY，F = 不建议进入 Git 收尾。**

**停止执行，等待用户授权。** 在用户明确修正 P1/P2 并授权前，不执行任何 Git 收尾动作。