# M10 最终独立复审报告

> 审查性质：**只读独立复审**。除本报告外，本轮不修改任何代码、测试、历史证据或既有文档；不暂存、不提交、不推送、不合并、不 rebase、不打 Tag、不提测。
> 项目：`D:\OceanBase-2026\powercontext-minimax`
> 分支：`minimax/sdd-context`
> HEAD：`52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`（复审前后一致）
> 审查时间：2026-10-31 20:26 +08:00（Asia/Shanghai）
> 审查对象：M0～M9 的最终代码、测试、运行时证据、哈希与文档，**不是**复述 M9 报告的结论。

## 0. 结论速览

| 判定项 | 结论 |
|---|---|
| **A. 代码质量** | **APPROVE**（仅生产代码/功能行为层）：未发现新的 P1/P2 生产缺陷；真实 diff、artifact guard、E1、E2 均通过独立复核。 |
| **B. 官方六项** | **6 PASS / 0 FAIL / 0 NOT VERIFIED**。 |
| **C. E1** | **PASS**：26/26，mock，3 个独立 PID；没有把 E1 当作 E2。 |
| **D. E2** | **PASS**：真实 PowerContext 1.4.0；VM 三进程 12/12，Windows live 36/36。 |
| **E. 测试质量** | **FAIL（仅测试独立性/卫生层）**：P3-M8-3 仍然存在；`test_m7_state_recovery.py` 的 artifact 正向仍是同一 GET 自比较，旧 M5 正向测试也未改，E1 还保留一个固定元数据断言。生产行为有独立测试和 E2 覆盖，但“测试质量全绿”不能成立。 |
| **F. 交付完整性** | **PASS（带 2 个非阻塞证据缺口）**：四份 M9 文档、E1/E2、diff、负向测试、哈希、链接、静态/密钥扫描齐全；E2 未把最终 Python 源文件哈希嵌入运行结果，且没有单独的 E2 console log。 |
| **G. Git 收尾** | **NOT READY**：HEAD/分支正确、tracked/staged 为空，但 E 栏的 P3 测试债务未关闭，且本轮明确未获授权做 Git 收尾。 |
| **H. 整体结论** | **PARTIAL**：官方六项和真实行为已经达到；生产代码可以 APPROVE，但不能给出“测试质量/交付证据全部无保留”的 ACCEPTED。 |

**核心判断：** M8 的两个 P2 已经真正关闭；M9 新增的 artifact 独立测试是有效的，E2 也是真实的。剩余问题不是官方六项的功能失败，而是 **P3-M8-3 测试独立性债务**。因此本轮不是全盘否定 M0～M9，也不是直接按 M9 的“非阻塞”声明判 PASS。

---

## 1. 复审边界与方法

### 1.1 只读基线

实际执行：

```text
git -C D:\OceanBase-2026\powercontext-minimax rev-parse HEAD
52f5f60f08cf7eeda54abcb63cd60d0ca14a2816

git -C D:\OceanBase-2026\powercontext-minimax rev-parse --abbrev-ref HEAD
minimax/sdd-context

git -C D:\OceanBase-2026\powercontext-minimax diff --name-only
(空)

git -C D:\OceanBase-2026\powercontext-minimax diff --cached --name-only
(空)

git -C D:\OceanBase-2026\powercontext-minimax ls-files --others --exclude-standard
全部位于 minimax/ 下；没有其他赛道目录的改动。
```

本轮没有执行任何写 Git 的命令；没有修改 `metrics.mjs`、冻结 Node 测试、v1/v2 规格、历史 diff、`messages.jsonl`、M4/M6/M8 报告或 PowerContext 服务源码。**本报告是唯一新增文件。**

### 1.2 独立性声明

以下结果由本轮独立重跑或独立读取原始证据得到，不采用 M9 文档中的结论作为事实来源：

- 在完整实际仓库布局的隔离 copy 中重做 diff 前向/反向；
- 从 M3 的真实 POST 请求体重新计算 artifact digest；
- 独立重跑 Python/Node/静态/链接检查；
- 直接读取 E2 的原始 `m9_e2/*.json` 和 live acceptance JSON；
- 独立构造 P3 自比较探针；
- 独立复核受保护哈希和 M9 文件哈希。

没有为了复审而重新写入生产 PowerContext scope；E2 使用 M9 已保存的真实运行证据。

---

## 2. M0～M9 成果核验

| 阶段 | 独立核验结果 | 证据 |
|---|---|---|
| M0 | 调查/复审文档存在，原始文件与复制件未改；M0 结论是历史基线，不是当前验收结论。 | `evidence/m0/MINIMAX_M0_AUDIT_REPORT.md`、`MINIMAX_M0_INDEPENDENT_REVIEW.md` |
| M1 | 授权、worktree、HEAD、分支基线存在；历史 REVISE 结论保留。 | `M1_EXECUTION_LOG.md`、`M1_COMPLETION_REPORT.md` |
| M2-A/SeekDB | 真实 SeekDB v1.4.0 查询链、SQL 日志、102 条 SQL、v1/v2 行数与 trace 均有证据；本轮未重写 DB。 | `m2a_seekdb_run.json`、`m2a_sql_log.txt`、`M2_SEEKDB_EVIDENCE.md` |
| M2-B/PowerContext | 原始 API 快照、三进程状态证据存在；历史 M2 结果仅作历史。 | `powercontext_openapi.json`、`m2b_*.json` |
| M2-C/MiniMax | 原始会话 `messages.jsonl` 哈希仍为 `2e9c3a9f...`；45 条消息、18 个含 toolCall 的 assistant 轮次、25 个 toolCall parts；`edit` 目标为 `metrics.mjs` 两次，临时文件一次。 | `minimax_session/`、`M2_MINIMAX_CODE_SESSION.md` |
| M3 | 真实 demo、v1/v2 context、PowerContext 三进程证据存在；当前 E2 另行独立。 | `m3_demo_run.json`、`m3_pc_*.json`、`M3_*` |
| M4 | 独立复审报告保留，未被覆盖；哈希与 M9 manifest 一致。 | `M4_FINAL_INDEPENDENT_REVIEW.md` |
| M5/M6 | M5 交付与 M6 独立审查保留；M6 的历史 FAIL/自比较结论未被伪装为关闭。 | `M5_*`、`M6_FINAL_INDEPENDENT_REVIEW.md` |
| M7 | M7 的 real-diff 合成路径问题、artifact 正向基线问题在 M8 被记录；M7 历史证据未删除。 | `M7_*`、`m7_metrics_roundtrip.diff` |
| M8 | P2-M8-1/P2-M8-2/P3-M8-3 报告保留；本轮对两个 P2 做独立复核，对 P3 做独立判定。 | `M8_FINAL_INDEPENDENT_REVIEW.md` |
| M9 | 四份 M9 文档、E1/E2、30/30 real-diff、17 个 artifact 测试、静态/链接/哈希证据齐全；四份文档的 M9 声明不作为本轮事实来源。 | `M9_*`、`m9_*` |

M0～M6 的旧状态全部是**历史阶段状态**；M7/M8 的旧 PARTIAL 行不应被删除或改写成当前 PASS。M9 的 `FINAL_EVIDENCE_INDEX.md` 和 README 已明确这一点。

---

## 3. P2-M8-1：真实仓库路径的 diff 往返

### 3.1 结论

**CLOSED。** 新补丁在**完整实际仓库布局**中：

- 真实仓库根为 `D:/OceanBase-2026/powercontext-minimax`；
- 补丁头为 `a/minimax/examples/target_project/src/metrics.mjs`；
- 前向只修改 1 个文件；
- 没有 `Skipped patch`；
- 前向 SHA256 为 `cfe12e3a...`，10873 B；
- 反向恢复为 `23fa4a7e...`，7303 B；
- 原始历史 diff 未被修改。

### 3.2 独立复现命令与结果

本轮独立脚本 `D:\tmp\m10_real_diff_review.py`（仓库外）把实际仓库复制到临时目录，排除 `.git`、`.venv-seekdb`、`.data`、`__pycache__`、`node_modules`；先在临时 copy 中将目标反向后恢复为 before，再前向应用：

```text
REAL_ROOT              D:\OceanBase-2026\powercontext-minimax
PATCH_HEADERS          diff --git a/minimax/examples/target_project/src/metrics.mjs
                       b/minimax/examples/target_project/src/metrics.mjs
COPY_TARGET_INITIAL    cfe12e3a... (10873 B)
REVERSE_CHECK_EXIT     0
REVERSE_STAT           1 file changed, 18 insertions(+), 121 deletions(-)
AFTER_REVERSE_SHA      23fa4a7e007630a597a099827fcf51bed54c8c4395928fc9b4c228ad732584f9 (7303 B)
FORWARD_CHECK_EXIT     0
FORWARD_STAT           1 file changed, 121 insertions(+), 18 deletions(-)
AFTER_FORWARD_SHA      cfe12e3a4745165a191bca54c5dd98da6f711956a92ac721fb5a3fe8adab8c8d (10873 B)
PATCH_SHA              3bc964d0859dc2dde8b6813338d85ab728d5cd648ba20299a6269dd52de2f3a5 (6472 B)
```

前向/反向输出中没有 `Skipped patch`；`--stat` 均为 1 file changed。

历史文件独立核对：

| 文件 | 字节 | SHA256 | 结论 |
|---|---:|---|---|
| `evidence/m2c_metrics.diff` | 6755 | `daafaa9f8214ed65f4abacba1c6fe00d9554cc51117270b94b77cdca746fc724` | 未改 |
| `evidence/m7_metrics_roundtrip.diff` | 6440 | `417084b4f1a990ade73adf0a1bea350372bd5777e85a32747a1223a26369e079` | 未改 |
| `evidence/m9_metrics_roundtrip.diff` | 6472 | `3bc964d0859dc2dde8b6813338d85ab728d5cd648ba20299a6269dd52de2f3a5` | 新补丁 |
| 实际目标 | 10873 | `cfe12e3a...` | after，未改 |

M9 自己的 `m9_patch_roundtrip_result.json` 记录 30/30 checks、`ok=true`，与本轮独立结果一致；但本报告结论以本轮实际复现为准。见 [m9_metrics_roundtrip.diff](m9_metrics_roundtrip.diff)、[m9_patch_roundtrip_result.json](m9_patch_roundtrip_result.json)。

---

## 4. P2-M8-2：artifact 独立内容与 digest

### 4.1 结论

**CLOSED。** expected digest 不再是 GET fixture 的复制：

1. save 内容来自 M3 真实 `POST /v1/scopes/{id}/artifacts` 请求体（`m3_pc_resume.json` 的 `requests`），不是 GET；
2. 服务端会给 content 补 `creation: null`，测试显式补该字段；
3. 期望 digest 由测试文件内的独立实现计算：
   `sha256:` + SHA256(RFC 8785 canonical JSON)；
4. GET fixture 是独立 JSON 对象；
5. guard 额外计算 `content_digest_matches_content`，即使两侧同一个错误 digest，只要不对应 GET 内容也会失败。

### 4.2 独立复算

直接读取 M3 原始文件：

```text
GET_DIGEST   sha256:8c9041d5d2e0293d23a0c1395c23c188375ecd83b6006ba4d460bb14bf09e89c
COMPUTED     sha256:8c9041d5d2e0293d23a0c1395c23c188375ecd83b6006ba4d460bb14bf09e89c
MATCH        True
POST_FOUND   True
POST_CONTENT_EQ_GET True
```

PowerContext 1.4.0 源码确认（只读旁路检出）：

```text
D:\OceanBase-2026\powercontext-embedding\src\powercontext\builtin\persistence\artifact_readers.py:162-164
_content_digest(value) =
    "sha256:" + sha256(rfc8785.dumps(value)).hexdigest()
```

本机未安装 `rfc8785`，但当前 ASCII 任务态 JSON 与 `json.dumps(..., sort_keys=True, separators=(",", ":"), ensure_ascii=False)` 规范等价；M3 和 E2 两个真实样本均复算一致。生产 guard 的实现见 [evidence_guards.py](../scripts/evidence_guards.py#L106)（第 106 行起），完整测试见 [test_m7_artifact_readback.py](../tests/unit/test_m7_artifact_readback.py)。

### 4.3 a～e 场景独立重跑

```text
.\.venv-seekdb\Scripts\python.exe -B -m unittest tests.unit.test_m7_artifact_readback -v
Ran 17 tests in 0.010s
OK
```

实际有效测试：

| 编号 | 测试 | 结果 |
|---|---|---|
| a | `test_same_wrong_digest_on_save_and_get_fails` | PASS：`content_digest` 两边相等，但 `content_digest_matches_content` 为 false，整体 `ok=False` |
| b | `test_save_content_wrong_get_content_correct_fails` | PASS：save content 被篡改，失败 |
| c | `test_save_digest_wrong_get_digest_correct_fails` | PASS：save digest 被篡改，失败 |
| d | `test_save_correct_get_digest_wrong_fails` | PASS：GET digest 被篡改，失败 |
| e | `test_positive_path_passes_with_independent_save_content` | PASS：独立 save content + 独立 expected digest，通过 |

测试不是只检查两侧 digest 字符串相等：`content_digest_matches_content` 会重新计算 GET 内容的 canonical hash；`test_original_save_content_has_expected_digest` 还断言 save 内容与 GET 内容相等、expected digest 与 GET digest 相等。

**该项独立判定：CLOSED，不是 PARTIAL。**

---

## 5. P3-M8-3：测试质量最终判定

### 5.1 具体位置

**（1）状态恢复测试的自比较**

文件：[tests/unit/test_m7_state_recovery.py](../tests/unit/test_m7_state_recovery.py#L161)（第 161 行起）

```python
def test_artifact_id_mismatch_fails_recovery(self) -> None:
    artifact = self.fixture["artifact_get"]
    text = artifact["content"]["text"]
    record = {
        ...
        "content_text": text,
        "content_payload": json.loads(text),
        "content_digest": artifact["content_digest"],
    }
    good = json.loads(json.dumps(artifact, ensure_ascii=False))
    good_check = validate_artifact_readback(record, good)
    self.assertTrue(good_check["ok"], good_check)   # 正向仍是同一 GET
```

`record` 与 `good` 都来自同一个 `artifact_get`；`good_check` 的 content/digest 正向是自比较。后续 `bad` 篡改 artifact_id 的负向传播是有效的，但这不能证明正向 record 是独立构造的。代码注释“Build the record and fetched response independently”与实际代码不符。

**（2）M5 旧正向测试**

文件：[tests/unit/test_m5_evidence_guards.py](../tests/unit/test_m5_evidence_guards.py#L99)（第 99 行起）

```python
def artifact_record(fixture):
    artifact = fixture["artifact_get"]
    text = artifact["content"]["text"]
    return {
        ...
        "content_text": text,
        "content_payload": json.loads(text),
        "content_digest": artifact["content_digest"],
    }
```

`ArtifactReadbackTests.setUp` 用同一 GET 构造 `record` 和 `fetched`；`test_real_artifact_readback_passes` 仍是同一 GET 的正向自比较。M9 没有改这个历史测试。

**（3）E1 固定元数据检查**

文件：[scripts/m7_e1_three_process.py](../scripts/m7_e1_three_process.py#L207)（第 207 行）

```python
"mock_service_not_real_powercontext": True,
```

这是固定常量，不是从进程/HTTP 行为推导出来的；它不应被当作第 26 个独立行为证明。E1 的 25 个其他检查仍包含真实进程、真实 HTTP、状态文件和 artifact 往返，故 E1 本身不受影响。

### 5.2 独立探针

本轮在仓库外构造“record 和 fetched 都是同一个自洽但错误的内容”：

```text
SELF_CONSISTENT_WRONG_OK True
CHECKS {"artifact_id": true, "content": true,
        "content_digest": true, "content_digest_matches_content": true,
        "content_payload": true, "family": true, "fetched_object": true,
        "revision": true, "scope_id": true}
```

这说明：如果 save record 和 GET 同时被替换成同一个错误内容并配以对应的错误 digest，`validate_artifact_readback` 仍会通过。guard 无法知道“正确基线”，必须由测试提供独立 save 内容/摘要。M9 的新 artifact 测试提供了这个基线，但上述两个旧测试没有。

### 5.3 是否影响官方第 5 项（状态复用）

**不影响第 5 项的运行事实，但影响测试质量评分。**

- 生产行为有独立证据：E2 的 12/12 断言、live `verify_all` 的 12/12 状态断言、`test_m7_state_recovery` 的 8 个独立 expected 字段测试；
- 因此不能因为 P3 就判官方第 5 项 FAIL；E2 真实服务已证明 task-002 读取 task-001 的 `prior_task_id` / `prior_artifact_id` 并生成下一任务上下文；
- 但也不能因为“E2 通过”就把 P3 写成测试质量 PASS：`good_check` 的正向独立性和 M5 旧测试仍是真实的自比较，且 E1 的固定常量被计入 26/26。

### 5.4 生产代码正确性与测试质量问题必须分开

- **生产代码层：** 未发现 guard 逻辑错误；新增 `content_digest_matches_content` 能拒绝“两侧同一个错误 digest”；本轮探针证明的是测试基线缺失，不是生产函数在已知正确内容下误判。
- **测试质量层：** P3 是**真实的、仍然 OPEN** 的测试构造问题；它不导致官方六项功能失败，但足以让 E 栏 FAIL，不能把测试质量标为全绿。
- **建议的最小修复（本轮未执行）：** 让 `test_m7_state_recovery` 的 record 使用独立 save 字面量或复用 M9 的 `record_from_save()`；对 M5 旧测试加历史标注或改为独立 record；把 E1 的第 26 项改名为 `label_mock_service`，不计入行为断言。只需改测试代码，不需要改生产逻辑或重跑 E2。

---

## 6. E2 真实验证核对

### 6.1 证据来源

直接读取：

- [m9_e2_three_process.json](m9_e2_three_process.json)
- [m9_e2/m3_pc_init.json](m9_e2/m3_pc_init.json)
- [m9_e2/m3_pc_resume.json](m9_e2/m3_pc_resume.json)
- [m9_e2/m3_pc_verify.json](m9_e2/m3_pc_verify.json)
- [m9_acceptance_live_result.json](m9_acceptance_live_result.json)

M10 没有再次写入生产 scope；按授权要求使用现有证据并独立做内容级核验。

### 6.2 三进程与退出码

原始 `process` 字段：

```text
init   pid=36568  mode=init    started_at=2026-10-31T11:59:22+00:00  exit=0
resume pid=36621  mode=resume  started_at=2026-10-31T11:59:23+00:00  exit=0
verify pid=36680  mode=verify  started_at=2026-10-31T11:59:23+00:00  exit=0
```

三个 PID 互不相同；摘要记录 3 个 distinct PIDs。`m9_e2_three_process.json` 的 `stages` 中 init/resume/verify 退出码均为 0，`stderr_bytes` 均为 0。

### 6.3 scope、artifact、revision

```text
scope           scp_78kcsbcpg6ypfjpz7ebfasvcn5
artifact_one    art_0eee3a29d3454ce6b9b316a961696377  revision 1
artifact_two    art_8f78cf8034f74d32917c3e1607526490  revision 1
```

原始 verify 的 `artifact_get` 与摘要一致；`scope_id`、`artifact_id`、`family`、`revision` 均匹配。

### 6.4 内容与 digest 独立验证

从 `m9_e2/m3_pc_verify.json` 独立复算：

```text
PID           36680
SCOPE         scp_78kcsbcpg6ypfjpz7ebfasvcn5
ARTIFACT      art_8f78cf8034f74d32917c3e1607526490
REVISION      1
DIGEST_MATCH  True
DIGEST        sha256:641d9cb5fc1ee186d94509e9681888925e9311760e5d945f06c27096f252733d
```

内容不是只比字符串：`content.text`、`content_payload`、`content_digest` 和 `content_digest_matches_content` 均为 true；重算 canonical digest 与 GET 值一致。verify 的 9 个 artifact checks 全为 true。

### 6.5 task-002 对 task-001 的真实引用

原始 resume/verify 证据：

```text
prior_task         m3-task-001
prior_artifact     art_0eee3a29d3454ce6b9b316a961696377
next_task          m3-task-002
loaded_state.context_snapshot.prior_task_id      m3-task-001
loaded_state.context_snapshot.prior_artifact_id  art_0eee3a29d3454ce6b9b316a961696377
loaded_state.context_snapshot.context_used       true
prepare.status                                   ready
prepare.contains_task_one                        true
prepare.contains_task_two                        true
```

`next_task_input` 也显式携带 `context_used=true`、`prior_task_id=m3-task-001`、`prior_artifact_id=art_0eee...`，不是只靠目录/时间推断。

### 6.6 36/36 与代码版本

`m9_acceptance_live_result.json`：

```text
generated_at  2026-10-31T12:07:10+00:00
git_head      52f5f60f08cf7eeda54abcb63cd60d0ca14a2816
overall       PASS
exit_code     0
checks        36/36 PASS
matrix        1..6 全 PASS
tests         Python 66 OK; Node full 10, target 6, regression 4
```

其中 target/spec 哈希与当前受保护文件一致：

```text
metrics.mjs          cfe12e3a...
forecast-cost.test   094cc34a...
metrics.test         910f6ed7...
spec-v1               1f9e2fe2...
spec-v2               25aed103...
```

**关于“最终代码 SHA”的边界：** Python 源文件全部是 untracked，HEAD 本身不包含这些文件，因此不能用一个 Git SHA 固定 Python 代码。`m9_acceptance_live_result.json` 只嵌入 `git_head` 和上述 5 个受保护文件哈希，没有嵌入 `evidence_guards.py` 等 Python 源文件哈希。可用的独立旁证是：

- `evidence_guards.py` / `m7_mock_powercontext.py` mtime 为 19:54，早于 E2 的 19:59 和 live 的 20:07；之后没有再改生产逻辑；
- M9 `m9_evidence_hashes.json` 的 37 个 M9 文件哈希与本轮当前文件 37/37 一致；
- live 的 36/36 与本轮 Python 66/Node 10-6-4 行为一致。

**因此 E2 运行事实 PASS，但“运行结果内嵌最终 Python 代码哈希”这一可追溯性并未做到；这是残余证据缺口，不是 E2 功能失败。**

### 6.7 E2 判定

**D. E2 = PASS。** 真实服务、3 个独立 PID、真实退出码、真实 scope/artifact/revision、内容与 digest 独立复算、task-002 对 task-001 的引用均成立；没有使用 E1 mock，也没有在 M10 重写生产 scope。

---

## 7. 完整独立回归

### 7.1 本轮实际执行

| 层 | 命令 | 独立结果 |
|---|---|---|
| Python | `.\.venv-seekdb\Scripts\python.exe -B -m unittest discover -s tests -t .` | **66 tests OK，exit 0** |
| Node 全量 | `node --test`（target project） | **10 pass / 0 fail，exit 0** |
| Node 目标 | `node --test tests/forecast-cost.test.mjs` | **6 pass / 0 fail，exit 0** |
| Node 回归 | `node --test tests/metrics.test.mjs` | **4 pass / 0 fail，exit 0** |
| SeekDB | M9 live acceptance 的 demo/db 检查 | **v1.4.0，active_version=2，11 chunks，2 traces，v1/v2 各 3 行** |
| E1 | `m9_e1_three_process.json` | **26/26 true；3 PIDs；mock_http_service=true；real_powercontext_api=false** |
| E2 VM | `m9_e2_three_process.json` | **12/12；3 PIDs；exit 0/0/0** |
| E2 live | `m9_acceptance_live_result.json` | **36/36；6/6 matrix；PASS；exit 0** |
| Real-diff | 独立临时完整仓库布局 | **前向/反向各 1 file；SHA 精确匹配；无 skip** |
| 静态扫描 | `m7_static_scan.py` | **12 测试文件，weak_total=0；15 文档，doc_secret_hits=0；ok=true** |
| 密钥扫描 | 精确 token 内存匹配 | **TOKEN_LEN=64，TOKEN_HITS=0** |
| 链接 | `check_evidence_links.py` | **M9 证据为 41/0；写入本报告后独立复查为 42/0** |
| 哈希 | M9 manifest + 本轮复核 | **protected 11/11，M9 files 37/37，0 mismatch** |

本轮没有重跑 `verify_all.py` 的 live 模式，因为该操作会再次写入生产/验收 scope；授权明确要求“现有证据充分，不要再写生产 scope”。E2 证据已是 M9 真实运行的原始输出，本轮做了内容级独立核验。

### 7.2 官方六项矩阵

| 官方项 | 判定 | 独立依据 |
|---|---|---|
| 1 能够运行 | **PASS** | Python 66、Node 10/6/4、setup/demo 可执行；live 环境记录 Python 3.12.9 / Node v24.15.0 / pylibseekdb 1.4.0.post2。 |
| 2 MiniMax 实际参与 | **PASS** | `messages.jsonl` 原始哈希 `2e9c3a9f...`；45 消息 / 18 toolCall 轮次 / 25 parts；2 次编辑 `metrics.mjs`；`m2c_metrics.diff` 与目标改后文件一致。 |
| 3 上下文正确 | **PASS** | `m3_demo_run.json`、`m2c_context_bundle.json` 的 v1/v2 context；E2 prepare 同时含 task-001/task-002；`context_used=true`。 |
| 4 数据库实际参与 | **PASS** | SeekDB `5.7.25-OceanBase seekdb-v1.4.0.0`；v1/v2 rows、chunk/trace、真实向量距离查询均有证据；不是纯内存替身。 |
| 5 状态能够复用 | **PASS** | E2 12/12 + live 36/36；task-002 显式引用 task-001 的 prior task/artifact；新进程读取、prepare 和下一任务上下文均成立。P3 只影响测试质量，不影响该生产事实。 |
| 6 代码修改有效 | **PASS** | 目标测试 6/6、回归 4/4；改前红基线/改后绿结果作为历史保留；目标文件 after SHA `cfe12e3a...`。 |

**官方六项：6 PASS / 0 FAIL / 0 NOT VERIFIED。**

### 7.3 受保护文件与 MiniMax 原始会话

受保护文件独立哈希全部一致：

```text
metrics.mjs             cfe12e3a...  10873 B
forecast-cost.test.mjs  094cc34a...   2834 B
metrics.test.mjs        910f6ed7...   2853 B
specs/v1               1f9e2fe2...   1716 B
specs/v2               25aed103...   3834 B
m2c_metrics.diff       daafaa9f...   6755 B
m7_metrics_roundtrip   417084b4...   6440 B
messages.jsonl         2e9c3a9f... 261186 B
M4 review              ff08d22a...
M6 review              b7981ea1...
M8 review              aabd221d...
```

`messages.jsonl` 的 45 条消息和 25 个 toolCall parts 未变；原始证据没有被本轮重写。M9 manifest 记录 11 个 protected 文件 + 37 个 M9 文件，本轮复核 **0 mismatch**。

---

## 8. 剩余风险与证据缺口

### 8.1 P3-M8-3（OPEN，P3，测试质量）

- `test_m7_state_recovery.py:161-178` 的 record/good 来自同一 GET；正向 `good_check` 是自比较；
- `test_m5_evidence_guards.py:99-122` 的旧正向测试同样来自同一 GET；
- `m7_e1_three_process.py:207` 的 `mock_service_not_real_powercontext=True` 是固定常量；
- 影响：测试独立性不足；不影响 E2 生产行为，不影响官方六项；但 **E 栏不能判 PASS**。

### 8.2 E2 代码版本可追溯性（P3，交付证据）

- E2 的 stage JSON 记录 PID/时间/内容，但没有记录当前 Python 源文件的整体哈希；
- live acceptance 只有 `git_head` 和 5 个受保护文件哈希；Python 源文件 untracked；
- 现有 mtime 和 M9 37/37 manifest 可旁证功能代码在 E2/live 前已定型且之后未改，但严格来说不是“运行结果内嵌 SHA”的强绑定。
- 不影响 E2 功能判定，但降低了可复制重放强度。

### 8.3 E2 运行日志与外部依赖（P3，交付证据）

- `evidence/m9_e2/` 有 3 个原始 stage JSON 和摘要，但没有单独命名的 `m9_e2_execution.log`；执行命令主要记录在 `M9_EXECUTION_LOG.md`；
- E2 依赖 external PowerContext 1.4.0 和 VM 凭据，不能证明长期可用；
- 未做 Docker clean-machine 验证；SeekDB 是嵌入式单节点。
- 这些是环境边界，不是当前功能失败。

### 8.4 测试/文档状态

- `m9_static_scan` 的 `weak_total=0` 只覆盖 skip/only/todo/弱标记，**不能证明没有自比较**；本报告已用代码级定位补充；
- M9 文档是最终报告的草稿依据，不是本报告的替代；M9 的“P3 非阻塞”不被本报告直接采纳为 PASS 理由；
- README、M9 文档在 live 之后有更新，但只改文档/静态扫描，不改变 E2/live 的功能源码；M9 manifest 37/37 与当前文件一致。

---

## 9. 最终判定

| 层面 | 判定 |
|---|---|
| **A. 代码质量** | **APPROVE**：未发现新的 P1/P2 生产缺陷；真实 diff、digest guard、E1/E2 均通过独立复核。 |
| **B. 官方六项** | **6 PASS / 0 FAIL / 0 NOT VERIFIED**。 |
| **C. E1** | **PASS**：26/26，mock，3 个独立 PID；不作为 E2。 |
| **D. E2** | **PASS**：真实 PowerContext 1.4.0；VM 12/12、live 36/36；内容/digest 独立复算成立。 |
| **E. 测试质量** | **FAIL**：P3-M8-3 仍然真实存在；正向自比较没有被 M9 修复；E1 固定常量仍计入 26/26。 |
| **F. 交付完整性** | **PASS（带 P3 证据缺口）**：M0～M9 文档、四份 M9 文档、E1/E2、diff、负向测试、静态/密钥/链接/哈希证据齐全；E2 源文件哈希绑定和独立 console log 是改进项。 |
| **G. Git 收尾** | **NOT READY**：机械上 HEAD/分支/工作树正确，但测试质量 P3 未关闭，且本轮只读、未获授权提交。 |
| **H. 整体结论** | **PARTIAL**：官方六项已满足，生产代码可 APPROVE；但不是“测试质量/交付证据全无保留”的 ACCEPTED。 |

### 9.1 是否建议正式提交比赛平台

**建议：先做一次仅测试层的 P3 收尾，再提交；不建议直接以“全部测试质量 PASS”作为提交声明。**

具体只需处理三处，不改生产逻辑、不重跑 E2：

1. `test_m7_state_recovery.py` 的 artifact record 改为独立 save 内容/摘要，或直接复用 M9 artifact 测试的独立构造函数；
2. `test_m5_evidence_guards.py` 的旧正向自比较加历史标注并明确其不承担 M9 独立基线，或改为独立 record；
3. E1 的 `mock_service_not_real_powercontext=True` 改名为 label/元数据检查，不再计入行为断言数。

如果比赛提交截止时间优先，**官方六项已经可以提交**；但提交说明应明确 P3 测试债务，不能写成“无保留全绿”。本报告不建议在没有用户授权的情况下继续改代码或做 Git 收尾。

---

## 10. 复核结束状态

- HEAD 仍为 `52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`；
- 分支仍为 `minimax/sdd-context`；
- tracked diff / staged diff 为空；
- 未执行 `git add`、`git commit`、`git push`、`merge`、`rebase`、`tag`；
- 未提交比赛平台，未修改其他赛道目录，未修改 PowerContext 服务源码；
- 未输出、未写入真实 Token；
- **本报告写入后停止，等待用户决定是否修复 P3 以及是否授权 Git 收尾。**