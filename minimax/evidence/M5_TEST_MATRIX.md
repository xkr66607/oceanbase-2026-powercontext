# M5 测试矩阵

> **M7 更正（2026-10-31）**：本矩阵是 M5 历史记录。M5 的
> `git apply --reverse --check` 行返回 0 但实际跳过了 patch；M5 的 state
> 正向测试是 `deepcopy(expected)` 自比较。M7 已用独立补丁和独立状态/artifact
> 响应修复，见 [M7_TEST_MATRIX.md](M7_TEST_MATRIX.md)。

本矩阵明确区分测试层级，避免把内存适配器测试说成真实 SeekDB 集成，也避免把
历史 M3 结果说成本轮重新执行结果。

## 1. 层级总表

| 层 | 真实对象 | 测试/命令 | 本轮结果 | 证据 |
|---|---|---|---|---|
| A | Python 内存适配器/契约 | `python -B -m unittest discover -s tests -t . -v` | **PASS**：`Ran 39 tests ... OK`，exit 0 | `evidence/m5_python_tests.txt` |
| B | Node 目标功能 `src/metrics.mjs` | `node --test tests/forecast-cost.test.mjs` | **PASS**：6 pass / 0 fail，exit 0 | `evidence/m5_node_target.txt` |
| C | Node 回归 `src/metrics.mjs` 既有行为 | `node --test tests/metrics.test.mjs` | **PASS**：4 pass / 0 fail，exit 0 | `evidence/m5_node_regression.txt` |
| B+C | Node 全量 | `node --test` | **PASS**：10 pass / 0 fail，exit 0 | `evidence/m5_node_full.txt` |
| D | 真实嵌入式 SeekDB（`pylibseekdb` 文件库） | `python -B scripts/verify_all.py --output evidence/m5_acceptance_result.json` 中的 SeekDB 检查 | **PASS**：v1→v2、v2-only retrieval、真实 `COSINE_DISTANCE`、context bundle 均 PASS | `evidence/m5_acceptance_result.json`、`m5_verify_console.txt` |
| E | 真实 PowerContext HTTP + 三个新进程 | `python -B scripts/m3_powercontext_roundtrip.py init` | **NOT VERIFIED**：无法连接/无 token，exit 1 | `evidence/m5_powercontext_no_token.txt`、`m5_verify_console.txt` |
| 静态/格式 | 扫描、编译、UTF-8、脚本语法 | `verify_all.py` 的 static/format 检查；PowerShell Parser；本次内联静态扫描（9 个测试文件；4 个 M5 文档 + README，共 5 个文档） | **PASS**：静态标记 0 skip/0 only/0 todo；9 个测试文件 0 弱标记；5 个文档 0 真实 secret；4/4 `.ps1` OK；compileall 0。**[M7 更正]** 静态 0 标记不等于正向断言有效；M5 的 state 自比较已由 M7 修复 | `m5_verify_console.txt`、`m5_static_scan.txt`、`m5_powershell_parse.txt`、`m5_python_compile.txt` |
| 哈希 | 冻结文件 | `evidence/m5_hash_check.json` 的逐项 SHA256/字节核对 | **PASS**：全部 `ok: true` | `evidence/m5_hash_check.json` |
| 链接 | Markdown 相对链接 | `python -B scripts/check_evidence_links.py` | **PASS**：31 个 Markdown，`BROKEN_LINKS=0`，exit 0 | `evidence/m5_link_check_console.txt` |

> A 层明确是内存实现：`InMemorySpecStore`、`InMemorySourceIndex`、
> `InMemoryTaskStateStore`。A 层的 13 个原测试和新增 26 个 guard 测试都不是
> “真实 SeekDB 集成”。D 层才使用真实 `pylibseekdb`；E 层才使用外部 PowerContext。

## 2. 命令与退出码

| 命令 | 退出码 | 解释 |
|---|---:|---|
| `python -B -m unittest discover -s tests -t . -v` | 0 | 39 tests OK |
| `node --test` | 0 | 10/10 |
| `node --test tests/forecast-cost.test.mjs` | 0 | 6/6 |
| `node --test tests/metrics.test.mjs` | 0 | 4/4 |
| `python -B scripts/verify_all.py --output evidence/m5_acceptance_result.json` | 2 | 33 checks：32 PASS + 1 NOT VERIFIED；六项矩阵 5 PASS + 第 5 项 NV；exit 2 是**诚实**的 PARTIAL |
| `python -B scripts/m3_powercontext_roundtrip.py init` | 1 | `POWERCONTEXT_ACCESS_TOKEN is required`，E 层未执行 |
| `python -B scripts/check_evidence_links.py` | 0 | 31 Markdown，0 broken |
| `python -B -m compileall -q context_module scripts tests` | 0 | Python 全部可编译 |
| PowerShell Parser（4 个 `.ps1`） | 0 | 4/4 OK |
| 内联静态扫描（9 个测试文件；4 个 M5 文档 + README，共 5 个文档） | 0 | 静态弱标记 0；真实 secret 0；占位 token 不计为 secret |
| `git apply --reverse --check --unsafe-paths -- evidence/m2c_metrics.diff` | 0 | **[M7 更正] 无效**：实际 `Skipped patch` / 0 files changed，不能说明 diff 与当前 after 一致（不写入也不检查）；M7 新补丁已在独立副本中真实前向/反向应用 |

`verify_all.py` 在当前无 PowerContext 配置时实际是 **33** 项检查，不是 36 项；
有 token 时会增加 `powercontext/init`、`resume`、`verify`、`state-reused` 四项，
总数为 36。历史 M3 的 35 项结果保持为历史事实，不是本轮结果。

## 3. 新增测试：26 条

文件：`tests/unit/test_m5_evidence_guards.py`。全部测试只读取冻结 fixture；
负向测试逐项篡改一个字段并断言整体失败。

### P1-1 工具计数（2 条）

- `test_real_messages_counts`：45 消息、18 个含工具调用的轮次、25 个 parts、
  `bash 15 / read 5 / edit 3 / glob 1 / write 1`、目标 edit 2、临时 edit 1；
- `test_malformed_jsonl_fails`：坏 JSONL 必须抛错，不能静默计数。

### P1-2 artifact GET 一致性（10 条）

- 正向：真实 M3 fixture 的 artifact id / scope / revision / 完整 content /
  digest 全部一致。**[M7 更正]** M5 的 record 与 fetched 都取自同一
  `artifact_get`；M7 改为独立 save_response/get_response，并新增 `family`
  负向测试；
- 正向：无 digest 时回退完整 `content.text`，不能因可选字段缺失而误判失败；
- 负向 8 条：错误 artifact_id、错误 scope、错误 revision、错误 digest、记录有
  digest 但真实 GET 缺失、错误 content.text、错误 content payload、非对象 GET
  响应。

### P2-2 任务状态（6 条）

- 正向：**[M7 更正]** M5 这里是 `compare_task_state(expected, deepcopy(expected))`
  自比较，不能证明恢复成功；M7 已改为独立 expected + 序列化/反序列化 fetched；
- 负向 4 条：completed / todo / verification / task_id 被篡改；
- 混合 1 条：`context_uses_prior_state` 的正向与两种错误 prior id/artifact 组合；
- 以上合计 6 条（1 正向 + 4 纯负向 + 1 混合）。

### P2-1 real-diff（8 条）

- 正向：真实 6755-byte diff，before/after 哈希和字节数一致；
  **[M7 更正]** 这是校验器层面的 hunk 计算，不是 `git apply` 实际应用；M5 的
  `git apply` 行返回 0 但跳过了 patch。M7 新增独立副本中的真实前向/反向应用；
- 负向 7 条：纯字符串 fake diff、错误目标文件、截断 diff、篡改新增行、错误
  before 哈希、错误 after 哈希、空 diff。

**计数口径：** 26 条测试中，纯正向 5 条、混合 1 条（含正向和负向断言）、纯负向
20 条；因此可表述为“26 条新测试，其中 20 条纯负向，6 条覆盖正向路径（含 1 条
正负混合）”。不要把 26 条测试说成 26 条独立负向测试。

## 4. 覆盖点对照 M4 的 P1/P2

| M4 问题 | 本轮覆盖 |
|---|---|
| P1-1 旧报告把 18 个轮次当成 18 条 toolCall；edit 少算 | 原始 JSONL 重算 + `verify_all` 的 `evidence/minimax-tool-calls` + 2 条测试 |
| P1-2 `artifact_get_matches` 只查非空；completed/todo/verification 只做子串/名称匹配 | 真实 GET 身份/内容/digest 比较 + 完整 state 比较 + 10 + 6 条测试；12 项 verify 断言 |
| P2-1 `real-diff` 只查两个子串且用字符数 | 单文件/目标路径/hunk 重建/前后哈希/字节数/非空变更 + 8 条测试 |
| P2-2 状态恢复只检查字段存在 | 保存前结构化快照、item-by-item 比较、prior context、task/artifact id + 6 条测试 |

## 5. 未执行/未覆盖

- **E 层真实 PowerContext HTTP 往返**：无 token、无本地服务；不能伪造 PASS。
- 历史红基线 `tests 10 / pass 4 / fail 6 / exit 1`：MiniMax 会话历史证据；
  当前 `metrics.mjs` 已实现，不能在没有回退目标代码的情况下直接重放。
- Docker clean-machine、第二台机器、PowerContext 自身重启、生产并发/鉴权/TLS、
  语义 embedding 质量：均未在本轮执行，沿用 M3/M4 的边界说明。
- M3 历史 8/8 断言：旧脚本弱断言；本轮修复了脚本，但没有 token 重跑。**不能**
  把旧 8/8 当作新脚本的 12/12。