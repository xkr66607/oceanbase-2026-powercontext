# M5 完成报告

> **M7 更正（2026-10-31）**：本文保留为 M5 历史报告。M5 的 `git apply`
> 返回 0 实际是 `Skipped patch` / 0 files changed；M5 的 state 正向断言是
> `deepcopy(expected)` 自比较；M5 未包含 artifact `family` 负向测试。
> M7 已真实修复并重新验证，见 [M7_COMPLETION_REPORT.md](M7_COMPLETION_REPORT.md)。

## 0. 结论摘要

M5 已完成 M4 独立审核指出的四个修复代码与测试改动：

- P1-1：工具调用统计从原始 `messages.jsonl` 重算并修正文档；
- P1-2：artifact GET 从“id 非空”改为真实 id/scope/revision/content/digest 比较；
- P2-1：`real-diff` 从两个子串改为单文件/hunk 重建/前后哈希/字节数检查；
- P2-2：任务状态恢复从字符串存在性改为保存前结构化快照 + item-by-item 比较 +
  prior context 校验。

本轮本地/静态结果为 **PASS**：Python 39 tests、Node 10/6/4、真实嵌入式 SeekDB
检查、静态扫描、哈希、脚本语法和 Markdown 链接均通过。PowerContext 是外部 HTTP
服务；当前环境没有 token，E 层真实 API 三进程往返 **未执行**，因此
`verify_all.py` 本轮为 **PARTIAL / exit 2**（33 checks：32 PASS + 1
`NOT VERIFIED`），不是伪造的 PASS。历史 M3 的 35/35 没有被冒充为本轮结果。

**本轮不宣称“全部真实 API 已通过”，也不宣称可以无条件 APPROVE。** 本轮交付的是
可复核的代码修复和诚实的验证边界；下一步应做独立复审，若复审要求 E 层必须为
PASS，需先提供 PowerContext token。

## 1. 四项修复如何实施

### P1-1 工具调用统计

从 `evidence/minimax_session/messages.jsonl` 逐行重算，不读取旧报告里的统计：

- 45 条消息；
- 19 个 assistant 轮次，其中 18 个含 `toolCall`；
- 25 个 toolCall parts：`bash` 15、`read` 5、`edit` 3、`glob` 1、`write` 1；
- `edit` 3 次：目标代码 `src/metrics.mjs` 2 次、临时 `_spec_spotcheck.mjs` 1 次；
- 另有 1 次 `write` 写同一临时脚本；目标代码只有 `metrics.mjs` 的两处修改。

修改了 `M3_EXECUTION_LOG.md`、`M3_OFFICIAL_EVIDENCE_AUDIT.md`、
`OFFICIAL_ACCEPTANCE_MATRIX.md`、`M3_COMPLETION_REPORT.md`、
`M2_MINIMAX_CODE_SESSION.md`、`FINAL_EVIDENCE_INDEX.md` 和 `README.md`。
`verify_all.py` 新增 `evidence/minimax-tool-calls`，直接按上述口径重算并断言，
不再只检查消息条数。

### P1-2 artifact GET 一致性

新增 `scripts/evidence_guards.py` 的 `validate_artifact_readback()`：

- 比较保存响应记录与真实 GET 的 `artifact_id`、`scope_id`、`family`、`revision`；
- 比较完整 `content.text`，并解析后比较 `content_payload`；
- API 提供 `content_digest` 时比较保存后立即 GET 的摘要与第三进程 GET 的摘要；
- 任何一项不一致整体失败。

`m3_powercontext_roundtrip.py` 在 `init` / `resume` 保存后立即 GET 回读，把
identity、完整内容、摘要和 save response 写入 state；`verify` 在第三进程加载后
再做 12 项断言，其中 `artifact_get_matches` 不再用 `bool(id)`。

说明：`content_digest` 的算法没有公开可复算定义，历史 M3 证据中的
`sha256:8c9041d5…` 不是 `content.text` 的 SHA256，因此没有用“自行重算摘要”
冒充验证；验证的是真实 GET 的摘要值与完整内容一致、且跨进程稳定。

### P2-1 real-diff

`scripts/evidence_guards.py` 的 `validate_real_diff_file()` 检查：

- 文件存在、UTF-8、非空、单文件、new 侧指向目标 `src/metrics.mjs`；
- 每个 hunk 的 new 侧与当前目标文件逐行相等；
- 用 old 侧重建 before 源码，并核对 before/after SHA256 与字节数；
- 拒绝 header-only、纯字符串、错误目标、截断/篡改、空 diff；
- diff 字节数用 `len(path.read_bytes())`，真实为 **6755 bytes**。

历史 M3 输出中的 `6557 bytes` 是文本字符数（BOM/CRLF 解码后），不是文件字节数；
历史文件保留不改，M5 新结果已使用 6755。**[M7 更正]** M5 原记录的
`git apply --reverse --check --unsafe-paths -- evidence/m2c_metrics.diff`
虽返回 0，但实际输出 `Skipped patch` 且 `--stat` 为 0 files changed；0 不能
证明补丁被应用。M7 使用相对路径补丁并在独立临时副本中真实前向/反向应用，
见 `evidence/m7_patch_roundtrip_result.json`。

### P2-2 结构化状态恢复

- 保存前生成 `expected_state_one` / `expected_state_two`；
- 任务状态比较覆盖 `task_id`、`objective`、`status`、`spec_source_id`、
  `spec_version`、`completed`、`todo`、`verification`、`changed_files`、
  `context_snapshot`；
- `completed` / `todo` / `verification` 逐项比较（verification 还比较
  `name/status/command/output_excerpt/recorded_at`）；
- 校验 task-002 的 `context_snapshot` 确实是
  `prior_task_id=task-001`、`prior_artifact_id=<artifact one>`、`context_used=true`；
- 校验 task id 和 artifact id，不再用名称或非空字符串代替。

## 2. 新增多少正向/负向测试

新增 `tests/unit/test_m5_evidence_guards.py`，共 **26 tests**：

- 纯正向路径 5 条：真实 artifact 回读、无 digest 时回退完整 content、**M5 的
  task state 自比较**（[M7 更正] 该条为 `deepcopy(expected)` 自比较，不能
  证明恢复；M7 已改为独立 expected + 真实反序列化 fetched）、真实 tool 计数、
  真实 6755-byte diff；
- 正负混合 1 条：`context_uses_prior_state` 正向 + 错误 prior task/artifact 负向；
- 纯负向 20 条：artifact 8、state 4、JSONL 1、diff 7。

因此准确表述是：**26 条新测试，其中 20 条纯负向，6 条覆盖正向路径（含 1 条
正负混合）**。原 Python 13 条 + 新增 26 条 = 39 条；不是 26 条全部负向。

## 3. 每组真实命令与退出码

| 组 | 命令（在 `minimax/`） | 退出码 | 结果 |
|---|---|---:|---|
| Python | `.\.venv-seekdb\Scripts\python.exe -B -m unittest discover -s tests -t . -v` | 0 | `Ran 39 tests ... OK` |
| Node target | `node --test tests/forecast-cost.test.mjs`（target_project） | 0 | 6 pass / 0 fail |
| Node regression | `node --test tests/metrics.test.mjs` | 0 | 4 pass / 0 fail |
| Node full | `node --test` | 0 | 10 pass / 0 fail |
| SeekDB + 全量静态 | `.\.venv-seekdb\Scripts\python.exe -B scripts/verify_all.py --output evidence/m5_acceptance_result.json` | 2 | 33 checks：32 PASS + 1 NV；matrix 5 PASS + 第 5 项 NV（无 token 导致 PARTIAL） |
| PowerContext 尝试 | `.\.venv-seekdb\Scripts\python.exe -B scripts/m3_powercontext_roundtrip.py init` | 1 | `POWERCONTEXT_ACCESS_TOKEN is required` |
| 链接 | `.\.venv-seekdb\Scripts\python.exe -B scripts/check_evidence_links.py` | 0 | 31 Markdown / 0 broken |
| 编译 | `.\.venv-seekdb\Scripts\python.exe -B -m compileall -q context_module scripts tests` | 0 | 无错误 |
| PowerShell | 4 个 `.ps1` 的 `Parser::ParseFile` | 0 | 4/4 OK |
| diff 可逆 | `git apply --reverse --check --unsafe-paths -- evidence/m2c_metrics.diff` | 0 | **[M7 更正] 无效**：实际 `Skipped patch` / 0 files changed；M7 的相对路径补丁已真实前向/反向应用（`m7_patch_roundtrip_result.json`） |

## 4. 工具调用统计是否完全校准

是。统计已从原始 JSONL 独立重算，并由新增测试与 `verify_all` 检查双重固定：

- 总消息 45；
- 含工具调用的 assistant 轮次 18；
- toolCall parts 25（`bash` 15 / `read` 5 / `edit` 3 / `glob` 1 / `write` 1）；
- 总 edit 3；目标代码 edit 2；临时文件 edit 1；
- 目标代码只有 `src/metrics.mjs` 的两处编辑，临时脚本不是目标代码。

旧文档的“18 条 toolCall”是把轮次和 parts 混用，且把 edit 少算成 2；已在相关
旧报告中修正并标注 M5 口径。`M4_FINAL_INDEPENDENT_REVIEW.md` 中引用旧数字的
原始审核文字保持不动。

## 5. artifact GET 是否验证了真实内容一致性

代码层面：是。`validate_artifact_readback()` 对保存记录和真实 GET 做身份、完整文本、
payload、摘要的逐项比较；`m3_powercontext_roundtrip.py` 的 `init` 和 `resume` 都
执行保存后立即 GET 回读，`verify` 在第三进程再次 GET 并比较；12 项断言中
`artifact_get_matches` 是整体 `ok`，不是非空 id。

运行层面：**本轮没有验证真实服务**，因为无 token；`init` 返回 1，`verify_all`
标记 NOT VERIFIED。M3 历史 `m3_pc_verify.json` 的真实 GET 响应格式被用作 fixture
（`artifact_id`、`scope_id`、`content.text`、`content_digest` 等），但历史 8/8
是旧脚本弱断言，不能当作新脚本的真实运行结果。

## 6. real-diff 能否识别伪造/不完整 diff

能。新增 8 条测试中 7 条为负向，分别拒绝：

- 纯字符串 fake diff；
- 错误目标文件；
- 截断 diff；
- 篡改新增行；
- 错误 before SHA256；
- 错误 after SHA256；
- 空 diff。

正向检查同时验证 hunk new 侧与当前目标一致、old 侧重建的 before 哈希/字节数、
after 哈希/字节数、diff 非空变更和 `forecastCost` 新增。当前真实 diff 为
**6755 bytes**；历史结果中的 **6557** 是字符数，不是字节数。

## 7. 状态恢复是否使用结构化比较

是：保存前记录完整 `TaskState`，第三进程重新加载后比较全部字段；
`completed` / `todo` / `verification` item-by-item，verification 还比较五个子字段；
校验 task id、artifact id、scope、revision、content、digest；task-002 的
`context_snapshot` 必须引用 task-001 的 task id 和 artifact id，并带
`context_used=true`。任何一处变化都会让断言失败，脚本 exit 1。

本轮没有 token，所以没有真实跨进程执行；该结论仅限于代码/单元测试/历史 fixture
层面，已在测试矩阵标为 E 层待验证。

## 8. PowerContext 真实 API 本轮是否验证

**否。** 当前环境 `POWERCONTEXT_BASE_URL` / `POWERCONTEXT_ACCESS_TOKEN` 未配置，
`127.0.0.1:18000` 不可达；实际执行 `m3_powercontext_roundtrip.py init` 返回
`POWERCONTEXT_ACCESS_TOKEN is required`（exit 1）。`verify_all` 的
`powercontext/live-roundtrip` 为 `NOT VERIFIED`，六项矩阵第 5 项为
`NOT VERIFIED`，整体 PARTIAL / exit 2。

没有伪造任何真实 API PASS；M3 的历史 scope/artifact 和 8/8 只作为历史证据保留。

## 9. 还有哪些 NOT VERIFIED

1. E 层真实 PowerContext 三进程保存/恢复（无 token）。
2. 历史红基线 `tests 10 / pass 4 / fail 6 / exit 1` 的**当前重放**：当前目标代码
   已实现 `forecastCost`，且受保护文件不能回退，因此只能作为 MiniMax 历史证据，
   不能声称当前可直接重放。
3. M3 历史 8/8 断言：旧脚本弱断言；新脚本已改为 12 项严格断言，但本轮没有 token
   重跑；不能把旧 8/8 当成新 12/12。
4. Docker clean-machine、第二台机器、PowerContext 自身安装/重启、生产并发/鉴权/
   TLS、语义 embedding 质量：沿用历史边界，未在本轮执行。

## 10. 是否准备好进入下一轮独立复审

**可以进入“独立复审”阶段，但不是“已 APPROVE”。**

- 代码、测试、静态检查、哈希和文档修复已实际完成，并且没有 Git 写操作；
- 复审者可按 `M5_REVIEW_START_HERE.md` 复跑 A–D 与静态项；
- E 层在当前无 token 环境下必须得到 `NOT VERIFIED`/`PARTIAL`，这是正确的诚实结果；
- 若复审要求 E 层也必须 PASS，应先由用户提供可访问的 PowerContext 服务与 token，
  再执行 36 项 `--require-powercontext` 验证；在此之前不能声称 36/36。

建议复审结论用语：**M5 修复已完成，A–D/静态项可复核；E 层仍待真实 token 验证。**