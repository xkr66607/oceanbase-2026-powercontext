# M6 最终独立审查报告

> 审查性质：**只读独立复审**。除本报告外，不修改任何文件，不暂存、不提交、不推送、不打 Tag、不提测。
> 审查基线：`HEAD=52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`，分支 `minimax/sdd-context`。
> 审查时间：2026-10-31 19:01 +08:00。
> 审查对象：M5 的实际代码、测试、运行时证据与文档，**不是**复述 `M5_COMPLETION_REPORT.md` 的结论。
> 外部条件：`POWERCONTEXT_ACCESS_TOKEN` 与 `POWERCONTEXT_BASE_URL` 均为空（长度为 0），未创建 `.env`，未猜测 token。E 层真实 API 仍为 **NOT VERIFIED**。

## 0. 结论速览

| 项目 | 结论 |
|---|---|
| **A. 代码质量** | **APPROVE（仅代码逻辑层）**：未发现新的功能性 P1/P2 代码缺陷；本地 39 Python tests、10/6/4 Node tests、真实 SeekDB 检查均通过。此结论不等于整个 M5 交付包可无条件批准。 |
| **B. 四项整改** | `P1-1=PASS`、`P1-2=PASS（代码/静态；E 层 NV）`、`P2-1=FAIL（守卫代码 PASS，但 M5 的 git apply 证据是无效检查）`、`P2-2=PASS（代码/静态；E 层 NV）`。见第 3 节。 |
| **C. 测试质量** | **FAIL**：39 tests 全绿、20 条负向测试有效；但正向测试存在自比较，`family` 无专门负向测试，且没有覆盖真实 save→GET→第三进程 reload。见第 4 节。 |
| **D. 交付完整性** | **FAIL**：文件、哈希、链接基本齐全；但 M5 报告把一次 **0 files changed / Skipped patch** 的 git apply 命令写成“diff 与当前 after 文件一致”，证据结论不成立。见第 5 节与 P2-M6-1。 |
| **E. PowerContext 真实 API** | **NOT VERIFIED**：无 token；`init` 返回 1；`verify_all` 为 33 checks = 32 PASS + 1 NOT VERIFIED，PARTIAL / exit 2。历史 M3 的 35/35 和旧 8/8 没有被冒充为本轮结果。 |
| **F. Git 收尾** | **NOT READY**：HEAD/分支正确，无 staged/tracked 修改；审查基线为 155 个 untracked 文件，本报告写入后为 156 个（新增本报告），且 P2 证据/测试质量未收口，E 层未验证。本轮不做 Git 收尾。 |

**总体判定：CHANGES_REQUIRED，不是 APPROVE。**  
代码逻辑可以评为 APPROVE；但“M5 整改已全部可采信”这一交付结论不能通过，原因集中在 P2-1 的辅助证据无效和测试正向覆盖不足。不能为了全绿而修改测试预期或把历史结果冒充当前结果。

## 1. 独立审查边界与基线

本轮实际检查的基线：

```text
HEAD      52f5f60f08cf7eeda54abcb63cd60d0ca14a2816
branch    minimax/sdd-context
tracked   git diff --quiet -> exit 0; git diff --cached --quiet -> exit 0
untracked 155 files, all under minimax/
outside   minimax/ -> 0
token     POWERCONTEXT_ACCESS_TOKEN length = 0
base_url  POWERCONTEXT_BASE_URL length = 0
M6 file   evidence/M6_FINAL_INDEPENDENT_REVIEW.md (本报告，审查开始时不存在)
```

本轮读取和执行的命令均从 `minimax/` 或显式绝对路径运行；没有向被审查文件写入；完整 `verify_all.py` 在一个隔离副本中运行，以免测试生成的 `.data` 或缓存污染工作树。隔离副本和 SeekDB 临时目录已删除。

## 2. A — 代码质量

### 2.1 P1-1：工具调用统计

独立解析 `evidence/minimax_session/messages.jsonl` 的结果：

```text
rows=45  assistant=19  tool_turns=18  tool_parts=25
by_name={'bash': 15, 'read': 5, 'edit': 3, 'glob': 1, 'write': 1}
target_edits=2  temporary_edits=1
```

- 目标编辑：message 13、message 15，路径均以 `examples/target_project/src/metrics.mjs` 结尾；
- 临时编辑：message 19 的 `write` 和 message 25 的 `edit`，路径为 `.minimax/sessions/.../workspace/_spec_spotcheck.mjs`；
- `edit` 总数 3，其中目标 2、临时 1；`write` 1 不计入 `edit`。

该结果与 `verify_all.py` 的 `evidence/minimax-tool-calls` 断言一致，也与 M5 当前文档的 45/19/18/25 及 `bash 15 / read 5 / edit 3 / glob 1 / write 1` 一致。M4 历史审核文本中出现的旧统计被保留，不属于本轮误写；当前 M3/M2/FINAL/README 文档已按新口径标注。

**判定：PASS。** 没有发现把 18 个 assistant tool turns 写成 18 个 toolCall parts、或把 edit 少算成 2 的当前错误。

### 2.2 P1-2：artifact GET 一致性

代码检查项（`scripts/evidence_guards.py:120` 的 `validate_artifact_readback`）覆盖：

- `fetched_object`；
- `artifact_id`、`scope_id`、`family`、`revision`；
- `content`：逐字比较 `content.text`；
- `content_payload`：`json.loads(fetched_text)` 与保存前的 payload 结构相等；
- `content_digest`：记录有摘要时比较；记录缺摘要时明确走 `fallback: exact content.text comparison`，不伪造摘要。

`capture_artifact()`（`scripts/m3_powercontext_roundtrip.py:86`）的记录来源也符合“保存响应 + 立即 GET”的要求：

- identity 字段来自 **save response**，不是单纯从 GET 复制；
- 完整内容来自 **save request body**；
- digest 来自 **save 后的立即 GET**；
- 随后 `validate_artifact_readback(record, fetched)` 才做比较。

真实 API 结构核对：`evidence/powercontext_openapi.json` 的 `ArtifactRevision` 明确要求 `scope_id`、`family`、`artifact_id`、`revision`、`content`、`sources`、`artifacts`、`content_digest`；`ArtifactCreated` 也有 identity 字段。M3 的真实 GET fixture（`evidence/m3_powercontext/m3_pc_verify.json`）中 `artifact_get` 的实际键为 `scope_id / family / artifact_id / revision / content / content_digest` 等，`content` 还包含 `schema/kind/text/creation`。因此代码假设的返回结构与实际 OpenAPI 和真实历史响应一致。

限制与残余风险：

- 本轮没有 token，无法证明真实服务当前仍返回同一结构、同一摘要；E 层为 NOT VERIFIED；
- `content.text` 采用严格逐字比较；PowerContext 若对 `AtomicMemoryWriteContent.text` 做 NFC/trim 规范化，含可规范化字符的状态可能出现“服务端合法但 guard 判失败”的假阴性。当前 M3 状态文本是 JSON 且不含这类字符，所以本 fixture 不受影响，但这是一个未在真实环境验证的边界；
- 26 条测试中的 artifact 正向测试直接用 `artifact_get` 构造 record，再与同一 `artifact_get` 的副本比较（`tests/unit/test_m5_evidence_guards.py:49-60`），**没有覆盖 save response identity 与 GET identity 不一致的情况**。这属于测试质量问题，不是当前 guard 代码缺陷。见 P2-M6-2。

**判定：P1-2 代码/静态检查 PASS；真实 API 运行层 NOT VERIFIED。** 没有发现“只检查 id 非空”的旧缺陷仍在主路径中。

### 2.3 P2-1：real-diff 守卫

独立调用真实 `evidence/m2c_metrics.diff` 的结果：

```text
ok=True
hunks=1
diff_bytes=6755
added=121 removed=18
before=23fa4a7e007630a597a099827fcf51bed54c8c4395928fc9b4c228ad732584f9 (7303 B)
after =cfe12e3a4745165a191bca54c5dd98da6f711956a92ac721fb5a3fe8adab8c8d (10873 B)
new_side_matches_target=True
before_hash=True  after_hash=True  before_bytes=True  after_bytes=True
non_trivial_diff=True  forecast_added=True
```

`validate_real_diff()` 的检查覆盖目标路径、单文件头、hunk 结构、new 侧逐行匹配、old 侧重建、前后 SHA256/字节数、非空变更和 `forecastCost` 新增；`validate_real_diff_file()` 使用 `read_bytes()` 后得到 **6755**，不是字符数 6557。负向测试对纯字符串、错误目标、截断、篡改新增行、错误 before/after 哈希、空 diff 均有效拒绝。

但 **M5 把辅助的 git apply 检查写成了它并不是的东西**。独立复现：

```powershell
# 从 minimax/ 执行，命令与 M5 文档一致
git apply --reverse --check --unsafe-paths -- evidence/m2c_metrics.diff
# EXIT=0（表面上成功）

git apply --stat --unsafe-paths -- evidence/m2c_metrics.diff
# => 0 files changed
# EXIT=0

git apply --check --verbose --unsafe-paths -- evidence/m2c_metrics.diff
# => Skipped patch 'D:/OceanBase-2026/powercontext-minimax/minimax/examples/target_project/src/metrics.mjs'.
# EXIT=0
```

也就是说：该命令返回 0 是因为它 **跳过了 patch**，并没有证明“diff 与当前 after 文件一致”。M5 的 `evidence/m2c_metrics.diff` 的 `---`/`+++` 是带盘符的绝对路径（`a/D:\\AI-Fitness\\...`、`b/D:\\OceanBase-...`），在默认 `-p1`、绝对路径和 `--unsafe-paths` 的组合下被 Git 跳过；`--stat` 的 **0 files changed** 是直接反证。相关 M5 表述见：

- `evidence/M5_EXECUTION_LOG.md:213`：“diff 与当前 after 文件一致”；
- `evidence/M5_TEST_MATRIX.md:38`：同样结论；
- `evidence/M5_COMPLETION_REPORT.md:69-70`：只记录了 `返回 0`，没有记录跳过。

主 guard 的 before/after 哈希独立成立，因此 **P2-1 的代码逻辑 PASS**；但 **P2-1 的 M5 证据子检查 FAIL**。这是本轮新发现的 **P2-M6-1**，不能把 exit 0 当作一致性证明。若保留该辅助检查，应改用正确相对路径，或显式断言 `--stat` 确实报告 1 个文件变化；否则应以 `validate_real_diff_file()` 的哈希重建为准，并从报告中删除“git apply 返回 0 即一致”的错误表述。

### 2.4 P2-2：结构化状态恢复

代码路径（`scripts/m3_powercontext_roundtrip.py`）：

- `cmd_init` 在保存前生成 `expected_state_one`；
- `cmd_resume` 在保存 task two 前生成 `expected_state_two`，并将 `prior_task_id / prior_artifact_id / context_used` 写入 `context_snapshot`；
- `cmd_verify` 在第三进程 `adapter.load(task_two)`，比较：
  - `task_id / objective / status / spec_source_id / spec_version / completed / todo / verification / changed_files / context_snapshot`；
  - `completed`、`todo` 逐项；`verification` 逐项且比较 `name/status/command/output_excerpt/recorded_at`；
  - task id、artifact id、scope、revision、content、digest；
  - prior task id/artifact id 和 `context_used=true`；
- `state_assertions()` 生成 12 项断言；任何一项 False，`cmd_verify` 最终 `all(...)` 失败并返回 1。

独立用历史 fixture 调用 `state_assertions()` 得到 12 个键；核心状态 8 项在 fixture 的 `artifact_get.content.text` 上均为 True；篡改 `todos` 后 `todo_preserved=False`。这说明比较函数不是“字段存在即通过”。但测试本身主要验证 helper，没有测试 `cmd_init/resume/verify` 的真实三进程路径；真实跨进程仍为 E 层 NOT VERIFIED。

**判定：P2-2 代码/静态 PASS；E 层 NOT VERIFIED。** 未发现把字段存在当作状态恢复成功的残留主路径。

## 3. B — 四项整改逐项判定

| 整改 | 判定 | 依据 |
|---|---|---|
| **P1-1 工具调用统计** | **PASS** | 独立重算 45/19/18/25，`bash 15 / read 5 / edit 3 / glob 1 / write 1`；目标 edit 2、临时 edit 1；当前文档一致，M4 旧文仅作历史保留。 |
| **P1-2 artifact GET 一致性** | **PASS（代码/静态；E 层 NV）** | `validate_artifact_readback()` 覆盖 artifact_id/scope/family/revision/content.text/content_payload/content_digest；真实 OpenAPI 与 M3 GET fixture 结构匹配；负向测试有效。无 token，真实服务未验证。 |
| **P2-1 real-diff** | **FAIL（仅证据子检查）** | 主 guard 的 14 项检查、6755 bytes、before/after SHA256 和负向测试均通过；但 M5 用来“反证”的 `git apply --reverse --check` 实际为 **0 files changed / Skipped patch**，不能证明与当前 after 一致。见 P2-M6-1。 |
| **P2-2 状态恢复** | **PASS（代码/静态；E 层 NV）** | 保存前快照、10 字段结构化比较、completed/todo/verification 逐项、prior task/artifact id + context_used；独立 fixture 验证 helper 会拒绝 todo 篡改。真实三进程未执行。 |

这里把 P2-1 标为 FAIL，不是因为它“没有检查 diff”，而是因为它交给验收的 **git apply 证据**不成立；`validate_real_diff_file()` 本身独立通过。复核者必须同时看到这两个事实，不能只引用 “P2-1 guard 通过” 来掩盖证据错误。

## 4. C — 测试质量

### 4.1 实际重新运行

| 层 | 命令 | 本轮结果 |
|---|---|---|
| A Python | `.venv-seekdb\Scripts\python.exe -B -m unittest discover -s tests -t . -v` | `Ran 39 tests in 0.020s`，`OK`，exit 0 |
| B Node target | `node --test tests/forecast-cost.test.mjs`（target_project） | tests 6 / pass 6 / fail 0，exit 0 |
| C Node regression | `node --test tests/metrics.test.mjs` | tests 4 / pass 4 / fail 0，exit 0 |
| B+C Node full | `node --test` | tests 10 / pass 10 / fail 0，exit 0 |
| D SeekDB | 真实 `pylibseekdb` 文件库集成 | `db_version=5.7.25-OceanBase seekdb-v1.4.0.0`；v1_rows=3、v2_rows=3、v2_versions=[2]；active_version=2；context v2 含 code+tests；exit 0 |
| 静态 | `verify_all.py` 隔离副本 | 9 个测试文件，0 skip/only/todo/弱标记；compileall ok；12/12 UTF-8；Node syntax ok |
| PowerShell | 4 个 `.ps1` 的 `Parser::ParseFile` | 4/4 OK |
| Python AST | 39 个 `.py` 的 `ast.parse` | 0 syntax errors |
| 链接 | `check_evidence_links.py` | 写入本报告前 `CHECKED_MARKDOWN=31`；写入后 32（含本报告），两次均 `BROKEN_LINKS=0`，exit 0 |

M5 的 26 条新测试实际存在且全部通过；按文件统计为 Artifact 10、State 6、ToolCall 2、RealDiff 8，共 26 条，其中纯负向 20 条、纯正向 5 条、混合 1 条，与 M5 文档的计数口径一致。

### 4.2 弱断言/缺口（这是 C 判 FAIL 的原因）

1. **正向自比较（State）**  
   `tests/unit/test_m5_evidence_guards.py:141-144`：

   ```python
   def test_real_state_compares_equal(self):
       result = compare_task_state(self.expected, copy.deepcopy(self.expected))
   ```

   `expected` 和实际值来自同一份 fixture，且是深拷贝；这只能证明 `compare_task_state(x, x)` 为真，不能证明“保存前 expected vs 第三进程 reload 的 actual”一致。它不是 `assertTrue(True)` 那种语法弱断言，但逻辑上是自比较。

2. **Artifact 正向也未覆盖 save→GET identity**  
   `artifact_record()` 从 `artifact_get` 提取 identity，`fetched` 是同一 `artifact_get` 的深拷贝；正例没有覆盖“save response 的 artifact_id/scope/family/revision 与 GET 不一致”的情况。当前 `capture_artifact()` 代码确实使用 save response，但这段代码没有对应测试。

3. **缺少 `family` 负向测试**  
   用户明确要求检查 `family`。当前 10 条 Artifact 测试覆盖 artifact_id、scope、revision、digest、content.text、content_payload、非对象响应，**没有专门把 `family` 改错**。我独立做了该突变，guard 确实返回 `family=False`；但测试文件没有固定这个行为。

4. **缺少真实三进程路径测试**  
   没有测试 `cmd_init` / `cmd_resume` / `cmd_verify` 或 `state_assertions()` 的 12 项断言；本轮用 fixture 手工调用得到 12 项和 todo 突变结果，但这不等同于集成测试。E 层无 token，无法补真实运行。

5. **“0 弱断言”表述过强**  
   `M5_TEST_MATRIX.md:16` 和 `M5_EXECUTION_LOG.md:215` 的静态扫描结论是“0 skip/only/todo/弱标记”；它确实没有发现 `assertTrue(True)` 之类的语法标记，但不能推出“没有逻辑弱断言”。上面的自比较是反例。

**判定：C = FAIL。**  
这不是说 20 条负向测试无效：它们逐项突变并断言整体失败，确实能抓住错误返回；FAIL 的原因是验收级测试仍缺少真正的正向恢复和 save→GET identity 覆盖。若要修，正确做法是补测试，不是改测试预期或把自比较标成强断言。

## 5. D — 交付完整性

### 5.1 文件与哈希

M5 四个新文档均存在：

- `evidence/M5_EXECUTION_LOG.md`（12385 B）
- `evidence/M5_COMPLETION_REPORT.md`（10858 B）
- `evidence/M5_TEST_MATRIX.md`（6953 B）
- `evidence/M5_REVIEW_START_HERE.md`（5351 B）

新代码/测试与证据也在：

- `scripts/evidence_guards.py`（16695 B）
- `scripts/m3_powercontext_roundtrip.py`（15970 B）
- `scripts/verify_all.py`（22864 B）
- `tests/unit/test_m5_evidence_guards.py`（11312 B）
- `evidence/m5_artifact_hashes.json`（23 个文件）
- M5 运行日志、测试日志、哈希/链接/静态/编译/验证输出

独立核对 `m5_artifact_hashes.json`：**23 个文件，0 个 bytes/SHA256 mismatch**。受保护文件独立哈希也通过：

- `metrics.mjs`：10873 B，SHA256 `cfe12e3a4745165a...`；
- `forecast-cost.test.mjs`：`094cc34a...`；
- `metrics.test.mjs`：`910f6ed7...`；
- `specs/v1/forecast-cost.md`：`1f9e2fe2...`；
- `specs/v2/forecast-cost.md`：`25aed103...`；
- `messages.jsonl`：261186 B，`2e9c3a9f...`；
- `m2c_metrics.diff`：6755 B，`daafaa9f...`；
- `M4_FINAL_INDEPENDENT_REVIEW.md`：31956 B，`ff08d22a...`。

链接检查 31 个 Markdown / 0 broken；153 个文本文件 secret 模式扫描 0 命中；未发现 `.env`、Bearer 字面量、私钥或云厂商 token。

### 5.2 历史证据边界

- 历史 M3 的 **35/35** 仍出现在历史结果/控制台里，但 M5 当前报告明确标为历史，不冒充本轮；
- 历史 `m3_pc_verify.json` 的 **8/8** 是旧脚本的弱断言；M5 当前脚本的 12 项断言没有真实重跑，报告明确说明，不能把 8/8 当成新 12/12；
- 历史红基线 `tests 10 / pass 4 / fail 6` 是 MiniMax 会话历史，当前 `metrics.mjs` 已实现 `forecastCost`，受保护文件不能回退，因此不能声称当前可直接重放。

### 5.3 为什么 D 仍判 FAIL

文件本身没有遗漏，但 **交付内容的核心证据结论有一处不成立**：`M5_EXECUTION_LOG.md:213` 和 `M5_TEST_MATRIX.md:38` 把 `git apply --reverse --check` 的 exit 0 解释为“diff 与当前 after 文件一致”，而独立 `--stat` 是 **0 files changed**，`--verbose` 明确打印 `Skipped patch`。这不是小笔误，而是把“命令没报错”当成“内容已核对”。因此：

- 子项“文件齐全、哈希、链接、secret” = PASS；
- 子项“M5 证据结论准确” = FAIL；
- **D 总判定 = FAIL**，直到该表述被纠正或删除。

此外，`M5_TEST_MATRIX.md:37` 写“5 个 M5 文档”，实际是 4 个 M5 文档加 README；这是 P3 文档计数小问题，不单独升级。

## 6. E — PowerContext 真实 API

结论：**NOT VERIFIED**，不是 PASS，也不是 FAIL。

本轮实际观察：

```text
POWERCONTEXT_ACCESS_TOKEN length = 0
POWERCONTEXT_BASE_URL length = 0
.env exists = False
python -B scripts/m3_powercontext_roundtrip.py init
  -> POWERCONTEXT_ACCESS_TOKEN is required
  -> exit 1
verify_all.py（隔离副本）
  -> 33 checks = 32 PASS + 1 NOT VERIFIED
  -> matrix: item 5 = NOT VERIFIED
  -> OVERALL=PARTIAL, EXIT=2
```

可复核的 A–D 本地结果为：39 Python / 10 Node full / 6 target / 4 regression / 真实 SeekDB 集成 / 静态 / 哈希 / 链接全部通过；E 层没有 token，故 `powercontext/init`、`powercontext/resume`、`powercontext/verify`、`powercontext/state-reused` 未执行。有 token 时 `verify_all` 应为 36 项（33 - 1 + 4），本轮没有运行 36 项。

未做且不应做的事：

- 没有伪造真实 API PASS；
- 没有把历史 M3 35/35 或旧 8/8 说成本轮结果；
- 没有修改配置、猜测 token、启动替代 PowerContext；
- 没有把 `NOT VERIFIED` 说成 `FAIL` 或 `PASS`。

## 7. F — Git 收尾

本轮检查：

```text
HEAD                 52f5f60f08cf7eeda54abcb63cd60d0ca14a2816
branch               minimax/sdd-context
git diff --quiet     exit 0
git diff --cached --quiet exit 0
status --porcelain   155 lines, 155 all untracked under minimax/, 0 outside
```

本报告写入后会新增一个 untracked 文件：`minimax/evidence/M6_FINAL_INDEPENDENT_REVIEW.md`。除它以外，本轮没有新增/修改/删除项目文件。

**F = NOT READY。** 原因不是 Git 工作树混乱，而是：

1. P2-M6-1（git apply 证据无效）和 P2-M6-2（测试正向自比较/family 缺口）尚未处理；
2. E 层仍为 NOT VERIFIED，缺少 token 不能靠本地结果补齐；
3. 按要求，本轮不暂存、不提交、不推送、不打 Tag，等待用户决定。

## 8. 本轮新发现与分级

### P2-M6-1：P2-1 的 git apply 辅助证据是空检查

- **证据**：`git apply --reverse --check` 返回 0；`--stat` 输出 **0 files changed**；`--verbose` 输出 `Skipped patch 'D:/.../examples/target_project/src/metrics.mjs'`。
- **影响**：M5 报告据此宣称“diff 与当前 after 文件一致”，该结论没有证据支持。
- **不影响的**：`validate_real_diff_file()` 的 before/after 重建、SHA256、6755-byte 和负向测试独立通过。
- **建议**：改用正确相对路径的 git apply，或断言 `--stat` 至少 1 个文件变化；否则删除该辅助检查，只保留可复核的哈希重建。修的是证据表述/辅助命令，不是 `validate_real_diff` 的核心逻辑。

### P2-M6-2：测试正向路径不足

- `test_real_state_compares_equal` 是 `compare_task_state(expected, deepcopy(expected))` 的自比较；
- artifact 正向 record 从 `artifact_get` 构造，未覆盖 save response 与 GET identity 不一致；
- 没有 `family` 负向测试（独立手工验证 guard 会拒绝，但测试文件未固定）；
- 没有 `cmd_*`/三进程集成测试。
- **建议**：补 save response identity 的正向/负向测试、独立 expected/actual 状态测试、`family` 突变，以及 token 可用时的三进程 E2E；不要修改现有测试预期来“变绿”。

### P3-M6-3：文档计数小问题

- `M5_TEST_MATRIX.md:37` 的“5 个 M5 文档”与实际 4 个 M5 文档 + README 不一致；
- `M5_TEST_MATRIX.md:16` / `M5_EXECUTION_LOG.md:215` 的“0 弱断言”只覆盖静态标记，不能覆盖自比较逻辑。
- 不影响代码运行，但应在这轮证据修正时一并校正。

### 未发现的事项

- 未发现新的功能性 P1/P2 代码缺陷；
- 未发现 26 条新测试被删除/改名/改成 `skip`/`only`；
- 未发现冻结测试、`metrics.mjs`、两份 spec、`messages.jsonl`、`M4` 原始审核被修改；
- 未发现真实 secret 或 `.env`；
- 未发现把历史 M3 35/35 冒充成本轮 32+1 或 36 项。

## 9. 复核命令与结果摘要

| 命令/动作 | 独立结果 |
|---|---|
| JSONL 重算 | 45 messages / 19 assistant / 18 tool turns / 25 parts；bash 15、read 5、edit 3、glob 1、write 1；target_edits=2、temporary_edits=1 |
| Python unittest | 39 tests，OK，exit 0 |
| Node full / target / regression | 10/10、6/6、4/4，exit 0 |
| SeekDB embedded | 真实 v1/v2、COSINE_DISTANCE、active_version=2、context v2，exit 0 |
| verify_all isolated copy | 33 checks = 32 PASS + 1 NV；matrix 5 PASS + item 5 NV；PARTIAL / exit 2 |
| check_evidence_links | 写入报告前 31、写入后 32 Markdown；两次均 0 broken，exit 0 |
| M5 manifest | 23 files / 0 mismatch |
| Protected hashes | metrics / tests / specs / messages / diff / M4 all match |
| Python compile / AST | compileall ok；39 .py 0 syntax errors |
| PowerShell parser | 4/4 OK |
| Secret scan | 153 files，0 hits |
| git apply (M5 evidence) | exit 0 但 **0 files changed / Skipped patch** |
| PC init without token | exit 1，`POWERCONTEXT_ACCESS_TOKEN is required` |
| Git | HEAD/branch correct；baseline 155 untracked (156 after adding this report), all under minimax；0 staged/tracked |

## 10. 最终建议

1. **不要把 A=APPROVE 误读为整体 APPROVE**：代码逻辑通过，不等于交付证据和测试质量通过；总体仍为 **CHANGES_REQUIRED**。
2. 修正 P2-M6-1 的 git apply 证据表述或命令；不要把 exit 0 当作 diff 一致性证明。
3. 如要关闭 C，补真正的正向 save→GET identity 测试、独立 expected/actual 状态测试、`family` 负向测试和三进程 E2E；不要通过修改测试预期来消除失败。
4. E 层需要真实 token 后执行 `verify_all --require-powercontext` 或等价三进程脚本；在此之前，E 只能是 **NOT VERIFIED**。
5. 在这些事项和用户决定之前，**F 保持 NOT READY**；本轮不进行 Git 收尾。

**本轮没有修改代码、测试、M5 文档或冻结证据；唯一新增文件就是本报告。**