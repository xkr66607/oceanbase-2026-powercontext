# M7 最终质量整改执行日志

- 日期：2026-10-31（Asia/Shanghai）
- 项目：`D:\OceanBase-2026\powercontext-minimax`
- 分支：`minimax/sdd-context`
- HEAD：`52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`（未切换分支，未 commit/push/merge/rebase/tag）
- 授权范围：M7 直接修复并测试；不改 M2 核心实现，不改外部 PowerContext 源码，不做平台提交。
- 当前总状态：**PARTIAL，不是最终提交，也不是“真实 E2 已通过”**。原因是没有
  `POWERCONTEXT_ACCESS_TOKEN`，真实 PowerContext HTTP 三进程测试必须保持
  **NOT VERIFIED**。

## 1. M7-1：真实 diff 与真实反向应用

### 1.1 M5 的空检查根因

历史文件 `evidence/m2c_metrics.diff` 保持原样（6755 B，SHA256
`daafaa9f8214ed65f4abacba1c6fe00d9554cc51117270b94b77cdca746fc724`），但 M5
的命令：

```powershell
git apply --reverse --check --unsafe-paths -- evidence/m2c_metrics.diff
# M5 记录 EXIT=0；M5 把它解释成“diff 与当前 after 文件一致”
```

实际不是检查通过，而是 **patch 被跳过**：

- 文件带 UTF-8 BOM，且使用 CRLF；`diff --git`/`---`/`+++` 使用带引号的绝对
  Windows 路径，例如 `a/D:\AI-Fitness\...` 和 `b/D:\OceanBase-2026\...`；
- 默认 `-p1` 去掉 `a/`、`b/` 后，拼成 `D:/OceanBase-2026/...` 这样的路径；
  该路径不是当前工作树内的相对路径；
- `--unsafe-paths` 只取消安全检查，不会把工作树外的绝对路径映射回仓库；
  Git 因此认为没有可应用的路径，打印 `Skipped patch ...`，**退出码仍为 0**；
- `--stat` 显示 `0 files changed`，`--verbose` 显示 `Skipped patch
  'D:/OceanBase-2026/powercontext-minimax/minimax/examples/target_project/src/metrics.mjs'`。

诊断原始记录在 [m7_original_git_apply_diagnostic.json](m7_original_git_apply_diagnostic.json)。
因此 **绝不把 exit 0 单独作为证据**；M5 这条结论已按 1.4 节更正。

### 1.2 重新生成可应用的补丁

新增 [m7_patch_roundtrip.py](../scripts/m7_patch_roundtrip.py)，只从原始 hunk
重建 before、替换路径头、生成新补丁并验证，不修改原始 diff。生成结果：

| 项目 | 值 |
|---|---|
| 新补丁 | `evidence/m7_metrics_roundtrip.diff` |
| 新补丁大小 / SHA256 | 6440 B / `417084b4f1a990ade73adf0a1bea350372bd5777e85a32747a1223a26369e079` |
| 路径 | `a/examples/target_project/src/metrics.mjs` / `b/examples/target_project/src/metrics.mjs` |
| hunk | 1 个；新增 121 行，删除 18 行 |
| before | 7303 B，SHA256 `23fa4a7e007630a597a099827fcf51bed54c8c4395928fc9b4c228ad732584f9` |
| after | 10873 B，SHA256 `cfe12e3a4745165a191bca54c5dd98da6f711956a92ac721fb5a3fe8adab8c8d` |

新补丁不是“另一份代码改动”：它的 hunk body 与原始 diff 相同，只是把不可应用
的绝对路径头改成相对路径，并去掉 BOM/统一为 LF。原始 `m2c_metrics.diff`
字节级未改。

### 1.3 独立副本中的前向与反向应用

`m7_patch_roundtrip.py` 使用两个互不共享的 `TemporaryDirectory`：

1. 正向副本：写入重建的 before 7303 B，`git init` 后
   `git -c core.autocrlf=false apply`；结果必须是 10873 B 且 SHA256
   `cfe12e3a...`，即与当前真实 `metrics.mjs` **字节级一致**；
2. 反向副本：把**正向应用后的 10873 B 结果**复制到另一个独立临时目录，
   执行 `git apply --reverse`；结果必须是 7303 B 且 SHA256 `23fa4a7e...`。
   `reverse.source_sha256 == forward.actual_sha256` 是必过检查，避免用当前
   项目文件冒充“修改后的副本”。

两侧都执行 `--check`、`--stat`、`--numstat`，并断言：

- 实际影响文件数量 = **1**；
- 输出中不得出现 `Skipped patch`；
- 前向 after 与当前 `metrics.mjs` 的 SHA256 相同；
- 反向 before 与历史 before 的 SHA256 相同；
- 原始 diff 与其历史 SHA256 不变。

结果文件：[m7_patch_roundtrip_result.json](m7_patch_roundtrip_result.json)，`ok=true`，
16/16 checks 全为 true（含 `reverse_source_is_forward_result` 与
`forward_actual_matches_target`）。特别说明：本机 `core.autocrlf=true` 会把补丁应用结果
转成 CRLF，因此脚本显式使用 `git -c core.autocrlf=false`，否则字节哈希会多出
每行一个 `CR`，不能声称与当前 LF 文件一致。这是 M7 额外发现的真实风险。

### 1.4 M5 错误证据表述的更正

保留 M5 历史记录，但在以下文件中加入 **[M7 更正]**，把错误结论改为可核查的事实：

| 文件 | 被更正的表述 | 更正后的表述 |
|---|---|---|
| `M5_EXECUTION_LOG.md` | `git apply` EXIT=0 → diff 与 after 一致；state “真实自比较”；“0 弱断言”；5 个交付文档 | 实际 `Skipped patch`/0 files；自比较已由 M7 替换；静态 0 标记不等于有效断言；4 个 M5 文档 + README |
| `M5_TEST_MATRIX.md` | 同上；`git apply` 行通过；artifact 正向来自同一 GET | 补丁实际被跳过；M7 独立 save/get + family 负向；state 独立 expected/fetched |
| `M5_COMPLETION_REPORT.md` | `git apply` 返回 0 证明可逆；state 自比较正向 | 0 是空检查；M7 已真实前向/反向应用；自比较已修复 |

M4、M6 审核报告、M2 证据、messages、目标源码、冻结测试、v1/v2 规格、
`m2c_metrics.diff` 和全部历史 M3 结果均未改写。M5 的 26 条 M5 测试仍保留；
其中原来的自比较正向测试已改为独立 expected + 真实反序列化 fetched。

## 2. M7-2：状态恢复不再自比较

原 `test_m5_evidence_guards.py` 的
`compare_task_state(self.expected, copy.deepcopy(self.expected))` 是恒真自比较，
不能证明任何字段被检查。M7：

- 把该正向测试改为显式 `TaskState` 字面量 expected，另一侧由 fixture 的
  `artifact_get.content.text` 经 `json.dumps`/`json.loads` 再走适配器真实
  `_deserialize_state()`，两份数据不是同一对象；
- 新增 [test_m7_state_recovery.py](../tests/unit/test_m7_state_recovery.py)，
  共 **9 tests**：
  - 1 条独立 expected/fetched 正向测试；
  - 8 条单字段负向测试：`task_id`、`objective`、`status`、`completed`、`todo`、
    `verification`、`context_snapshot`、`artifact_id`（通过
    `state_assertions` 的 artifact check 传播）；
  - 每条负向都断言“整体 ok=False”且“只有对应字段为 False”，避免只改一个
    字符串却让其他断言悄悄通过。

执行：`Ran 9 tests ... OK`。M5 原 26 条仍全部通过。

## 3. M7-3：Artifact GET 的独立 save/read 响应

新增 [test_m7_artifact_readback.py](../tests/unit/test_m7_artifact_readback.py)，
共 **11 tests**：

- `save_response` 由独立的 POST 形状字面量 `SAVE_RESPONSE_JSON` 解析；
  `get_response` 由冻结 M3 GET fixture 单独解析；两者不是同一对象；
- 保存记录的身份字段来自 save 响应，GET 侧来自 get 响应；两侧都经过
  JSON 序列化/反序列化；
- 正向路径通过；
- 负向覆盖 `artifact_id`、`scope_id`、**`family`**、`revision`、`content.text`、
  `content_payload`、`content_digest`，以及非对象响应；
- 另有一条“family 错误不掩盖其他身份检查”的断言，证明每项独立判定。

`family` 负向测试是 M6 P2-M6-2 的直接修复。M5 的 10 条 artifact 测试仍保留，
但不再作为“独立 save/read”的唯一证明。

## 4. M7-4：真实三进程（E1，mock HTTP）

新增：

- [m7_mock_powercontext.py](../scripts/m7_mock_powercontext.py)：文件后端的
  PowerContext 1.4.0 形状 mock；实现 `POST /v1/scopes`、
  `POST /v1/atomic-memory/list`、`POST /v1/scopes/{scope}/artifacts`、
  `GET /v1/scopes/{scope}/artifacts/atomic-memory/{id}`、
  `POST /v1/context/prepare`；
- [m7_e1_three_process.py](../scripts/m7_e1_three_process.py)：启动 mock 服务
  进程，再依次启动三个独立 `python.exe` 客户端进程执行
  `m3_powercontext_roundtrip.py init/resume/verify`；
- [test_m7_three_process.py](../tests/integration/test_m7_three_process.py)：
  对 E1 结果做断言。

关键边界：

- 三个客户端 PID 必须互不相同（本轮最后一次结果文件中的值为
  `[36004, 28628, 17740]`，每次运行会变，以 `m7_e1_three_process.json` 为准）；
- 三个客户端只通过 HTTP 和同一个状态文件交互，不共享 Python 内存；
- mock 服务本身也是独立进程，状态存于临时 JSON 文件；
- Process A 建 scope + 保存 task-001；Process B 重新加载 task-001、生成
  task-002 并写入 prior artifact；Process C 重新加载 task-002、回读 artifact、
  校验 state/context；
- `second_state_context_points_to_first=true` 且
  `second_state_completed_prior_work=true`，证明 task-002 真正引用 task-001
  的 artifact/完成项，而不是只共享一个指针；
- 结果明确写入 `layer="E1"`、`mock_http_service=true`、
  `real_powercontext_api=false`、`e2_verified=false`。

证据：[m7_e1_three_process.json](m7_e1_three_process.json)、
[m7_e1_three_process_console.txt](m7_e1_three_process_console.txt)。

**这仍然不是 E2。** 它是 CLI/protocol integration test；mock 通过不能声称
真实 PowerContext 通过。

## 5. M7-5：测试层级与 E1/E2 边界

| 层 | 对象 | 本轮结果 |
|---|---|---|
| A | Python 单元/契约、内存适配器 | PASS：全量 Python 60 tests OK |
| B | Node 目标功能 `forecast-cost.test.mjs` | PASS：6/6 |
| C | Node 回归 `metrics.test.mjs` | PASS：4/4；全量 10/10 |
| D | 真实嵌入式 SeekDB（`pylibseekdb`） | PASS：verify_all 的 SeekDB v1/v2、v2-only retrieval、COSINE_DISTANCE、context bundle |
| E1 | mock HTTP + 三个独立 OS 进程 | PASS：见第 4 节；只是协议/CLI 集成 |
| E2 | 真实 PowerContext HTTP + 三个独立 OS 进程 | **NOT VERIFIED**：无 token；没有伪造 PASS |

E1 通过 **不等于** E2 通过。E2 在当前环境没有 `POWERCONTEXT_ACCESS_TOKEN`，
`m3_powercontext_roundtrip.py init` 的实际结果是 exit 1
（`POWERCONTEXT_ACCESS_TOKEN is required`），记录在
[m7_e2_no_token.txt](m7_e2_no_token.txt)。历史 M3 的 35/35 只是历史事实，
不是本轮 E2 重新执行结果。

## 6. M7-6：完整回归与证据

在项目 `minimax/` 下用 `.venv-seekdb` 执行；完整控制台见对应证据文件。

| 命令 | 退出码 | 结果 | 证据 |
|---|---:|---|---|
| `python -B -m unittest discover -s tests -t . -v` | 0 | `Ran 60 tests ... OK` | `m7_python_tests.txt` |
| `node --test`（target_project） | 0 | pass 10 / fail 0 | `m7_node_full.txt` |
| `node --test tests/forecast-cost.test.mjs` | 0 | pass 6 / fail 0 | `m7_node_target.txt` |
| `node --test tests/metrics.test.mjs` | 0 | pass 4 / fail 0 | `m7_node_regression.txt` |
| `python -B scripts/verify_all.py --output evidence/m7_acceptance_result.json` | 2 | PARTIAL：33 checks = 32 PASS + 1 NOT VERIFIED；matrix 5 PASS + 第 5 项 NV | `m7_verify_console.txt`、`m7_acceptance_result.json` |
| `python -B scripts/m7_patch_roundtrip.py` | 0 | 16/16 checks；前向/反向 1 文件、无跳过；反向源确为正向结果 | `m7_patch_roundtrip_result.json` |
| `python -B scripts/m7_e1_three_process.py --output ...` | 0 | E1 26 checks 全 true；3 个 PID | `m7_e1_three_process.json` |
| `python -B scripts/check_evidence_links.py` | 0 | 36 个 Markdown 本地链接可解析 / 0 broken | `m7_link_check_console.txt` |
| `python -B -m compileall -q context_module scripts tests` | 0 | 无错误 | `m7_python_compile.txt` |
| `python -B scripts/m7_static_scan.py --output ...` | 0 | 12 个测试文件 weak_total=0；真实 secret 0；占位 token 2 | `m7_static_scan.txt` |
| PowerShell `Parser::ParseFile` | 0 | 5/5 个 `.ps1` 可解析（4 个项目脚本 + venv Activate） | `m7_powershell_parse.txt` |
| `python -B scripts/m3_powercontext_roundtrip.py init`（无 token） | 1 | `POWERCONTEXT_ACCESS_TOKEN is required` | `m7_e2_no_token.txt` |

补充事实：

- `verify_all` 的 33 项中只有 `powercontext/live-roundtrip` 是
  **NOT VERIFIED**，其余 32 项 PASS；`overall=PARTIAL`，exit 2 是诚实的
  PARTIAL，不是测试失败；
- 六项验收矩阵为 5 PASS + 1 NOT VERIFIED（第 5 项“状态能够复用”）；
- D 层 SeekDB 的真实 `COSINE_DISTANCE` 查询在 `verify_all` 中 PASS；
- `m7_hash_check.py` 对 9 个受保护文件和 M7 交付物逐一核对 SHA256/大小；
- 目标源码仍是 10873 B / `cfe12e3a...`，两个冻结 Node 测试和 v1/v2 规格哈希
  未变；
- `messages.jsonl` 仍是 261186 B / `2e9c...`，未伪造或重写历史会话。

## 7. 交付文件

新增或更新的 M7 文件：

- 文档：`M7_EXECUTION_LOG.md`、`M7_COMPLETION_REPORT.md`、`M7_TEST_MATRIX.md`、
  `M7_REVIEW_START_HERE.md`；
- 脚本：`scripts/m7_patch_roundtrip.py`、`scripts/m7_mock_powercontext.py`、
  `scripts/m7_e1_three_process.py`、`scripts/m7_static_scan.py`、
  `scripts/m7_hash_check.py`；
- 测试：`tests/unit/test_m7_state_recovery.py`、
  `tests/unit/test_m7_artifact_readback.py`、
  `tests/integration/test_m7_three_process.py`；
- 证据：`evidence/m7_*`（补丁、E1、测试日志、静态扫描、哈希等）；
  `evidence/m7_m5_correction_hashes.json` 明确列出 M5 历史清单与 M7 修正后的
  5 个变化文件（README、M5 三份文档、M5 测试文件），避免把旧哈希快照当成当前值。

未修改 M2 核心实现，未修改外部 PowerContext 服务源码，未提交平台。
完成后停止，等待 M8 授权；不自行开始下一阶段。