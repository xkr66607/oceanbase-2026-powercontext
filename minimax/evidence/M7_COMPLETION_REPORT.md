# M7 完成报告（质量整改，不是最终验收）

- 项目：`D:\OceanBase-2026\powercontext-minimax`
- 分支：`minimax/sdd-context`
- HEAD：`52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`
- M7 范围：修复 M6 指出的真实 diff、自比较恢复、独立 artifact 回归、三进程
  证据、测试分层和 M5 错误表述。
- 结论：**M7 整改完成，可进入最终独立复核；但整体验收仍是 PARTIAL，不是
  ACCEPTED。** 原因不是代码失败，而是没有 `POWERCONTEXT_ACCESS_TOKEN`，真实
  E2 无法执行，必须保持 **NOT VERIFIED**。

## 1. 实际修复了什么

### 1.1 P2-M6-1：真实 diff 的“空检查”

- M5 的 `git apply --reverse --check --unsafe-paths` 返回 0 并非通过，而是
  因为 patch 的绝对 Windows 路径不在当前工作树中，Git 打印 `Skipped patch`
  且 `--stat` 为 0 files changed；
- 重新生成 `evidence/m7_metrics_roundtrip.diff`：相对路径、1 个 hunk、
  121 增 / 18 删、6440 B；
- 在独立临时副本中真实前向应用：7303 B before → 10873 B，SHA256
  `cfe12e3a...`，与当前 `metrics.mjs` 完全一致；真实反向应用：回到 7303 B，
  SHA256 `23fa4a7e...`；两次都是 1 个文件，无 `Skipped patch`；
- 原始 `evidence/m2c_metrics.diff`（6755 B / `daafaa9f...`）逐字节保留；
- M5 三份文档中的错误结论已逐条加入 **[M7 更正]**，没有删除 M5 历史。

证据：[m7_patch_roundtrip_result.json](m7_patch_roundtrip_result.json)、
[m7_original_git_apply_diagnostic.json](m7_original_git_apply_diagnostic.json)、
[M7_EXECUTION_LOG.md](M7_EXECUTION_LOG.md)。

### 1.2 P2-M6-2：状态恢复不再自比较

- 原 M5 正向测试 `compare_task_state(expected, deepcopy(expected))` 已替换；
- 新增 `tests/unit/test_m7_state_recovery.py`（9 tests）：显式 `TaskState`
  字面量作为 expected，fetched 由真实 JSON 序列化/反序列化 +
  `_deserialize_state` 得到，两份数据独立；
- 8 个单字段负向：task_id、objective、status、completed、todo、verification、
  context_snapshot、artifact_id；每项都证明 guard 会失败。

### 1.3 P2-M6-2：Artifact GET 的独立响应与 family

- 新增 `tests/unit/test_m7_artifact_readback.py`（11 tests）；
- `save_response` 由独立 POST 形状字面量构造，`get_response` 由独立 GET
  fixture 构造，两侧分别序列化/反序列化，不再从同一个 GET 对象构造两侧；
- 负向覆盖 artifact_id、scope_id、**family**、revision、content.text、
  content_payload、content_digest；`family` 负向明确通过。

### 1.4 P2-M6-2：真实三进程（E1）与 E1/E2 边界

- 三个独立 `python.exe` 客户端分别执行 init / resume / verify；
- mock HTTP 服务是第四个独立进程，状态写 JSON 文件，客户端不共享内存；
- task-002 的状态真正引用 task-001：prior_task_id、prior_artifact_id、
  prior completed 项均由 verify 进程重新读取并校验；
- 结果明确标记 `layer=E1`、`mock_http_service=true`、
  `real_powercontext_api=false`、`e2_verified=false`。

证据：[m7_e1_three_process.json](m7_e1_three_process.json)、
`m7_e1_three_process_console.txt`。

### 1.5 测试分层

A（Python 单元/契约）、B（Node 功能）、C（Node 回归）、D（真实 SeekDB）、
E1（mock 三进程）、E2（真实 PowerContext 三进程）已明确分开；E1 通过不等于
E2 通过。E2 当前是 **NOT VERIFIED**，原因见第 4 节。

## 2. 实际回归结果

| 检查 | 结果 | 证据 |
|---|---|---|
| Python 全量 | `Ran 60 tests ... OK`，exit 0 | `m7_python_tests.txt` |
| Node 全量 | 10 pass / 0 fail，exit 0 | `m7_node_full.txt` |
| Node 目标功能 | 6 pass / 0 fail，exit 0 | `m7_node_target.txt` |
| Node 回归 | 4 pass / 0 fail，exit 0 | `m7_node_regression.txt` |
| `verify_all` | 33 checks = 32 PASS + 1 NOT VERIFIED；matrix 5 PASS + 第 5 项 NV；exit 2（PARTIAL） | `m7_acceptance_result.json`、`m7_verify_console.txt` |
| D：真实 SeekDB | v1/v2、v2-only retrieval、真实 `COSINE_DISTANCE`、context bundle 均 PASS | `m7_acceptance_result.json` |
| E1：mock 三进程 | 26/26 checks、3 个唯一 PID、前向/反向状态均 true | `m7_e1_three_process.json` |
| E2：真实 API | **NOT VERIFIED**，无 token；M3 init exit 1 | `m7_e2_no_token.txt` |
| 真实 diff | 前向/反向各 1 文件，无 skip，哈希精确匹配 | `m7_patch_roundtrip_result.json` |
| 静态/编译 | 12 个测试文件 weak_total=0；真实 secret 0；compileall 0 | `m7_static_scan.txt`、`m7_python_compile.txt` |
| 链接 | 36 个 Markdown 本地链接可解析，0 broken | `m7_link_check_console.txt` |
| 受保护文件 | 9 个哈希/大小全部匹配 M6 时记录 | `m7_hash_check.json` |

`verify_all` 的 `overall=PARTIAL` 和 exit 2 不是测试失败：唯一非 PASS 是
`powercontext/live-roundtrip`，因为没有配置真实服务；这与 M7 的诚实边界一致。

## 3. 变更边界

- 未切换分支、未 `git add/commit/push/merge/rebase/tag`、未删除历史、未做平台
  提交；
- 未改 `metrics.mjs`、两个冻结 Node 测试、v1/v2 规格、`messages.jsonl`、
  `m2c_metrics.diff`、M4/M6 审核报告或全部历史 M3 结果；
- 未改 M2 核心实现（`context_module/`、真实 SeekDB 逻辑、PowerContext 服务）；
- 新增代码只在 M7 验证脚本、M7 测试和证据；
- M5 历史文档只做**逐条更正标注**，原命令和退出码仍可追溯。

## 4. 八个问题的逐条回答

> 以下按用户要求逐条回答，不以“测试绿”替代 E2 的真实状态。

1. **Real-diff 是否真正应用并反向应用？**
   **是。** `m7_metrics_roundtrip.diff` 在独立临时副本中前向应用到
   10873 B / `cfe12e3a...`，反向应用到 7303 B / `23fa4a7e...`；两次都是
   1 个文件，`Skipped patch` 为 false。原始 `m2c_metrics.diff` 未改。

2. **状态恢复自比较是否已消除？**
   **是。** M5 的 `deepcopy(expected)` 正向测试已替换；新测试的 expected 是
   显式 `TaskState` 字面量，fetched 经真实序列化/反序列化得到，两个对象
   独立；8 个字段负向全部能被识别。

3. **Artifact GET 是否使用独立 save/read 响应？**
   **是。** save 侧来自独立 POST 字面量，GET 侧来自独立 fixture；两侧分别
   JSON 序列化/反序列化，不再由同一个 GET 对象同时构造 record 和 fetched。

4. **`family` 负向测试是否通过？**
   **是。** `test_wrong_family_fails` 以及“family 错误不掩盖其他身份检查”
   两条都通过；`family="not-atomic-memory"` 时整体 `ok=False`，只该项为
   False。

5. **三进程测试是否真正使用独立 OS 进程？**
   **是（但仅 E1）。** init / resume / verify 是三个独立 `python.exe` 子进程，
   PID 互不相同；mock 服务也是独立进程，状态通过文件和 HTTP 传递，没有
   共享 Python 内存。该结论不适用于真实 PowerContext。

6. **E1 与 E2 是否明确区分？**
   **是。** E1 是 mock HTTP + 三进程，结果标记
   `mock_http_service=true`、`real_powercontext_api=false`；E2 是真实服务 +
   三进程，当前 **NOT VERIFIED**。文档和 JSON 都没有把 E1 写成 E2。

7. **真实 PowerContext API 是否通过？**
   **否 / NOT VERIFIED。** 当前没有 `POWERCONTEXT_ACCESS_TOKEN`，也没有可用
   真实服务；`m3_powercontext_roundtrip.py init` 的实际退出码是 1。历史 M3
   的 35/35 只是历史结果，不能当作本轮 E2 通过。

8. **是否达到最终独立复核条件？**
   **达到“可提交最终独立复核”的输入条件，但不等于验收通过。** M6 指出的
   真实 diff、自比较、独立 artifact、E1 三进程和 M5 错误表述均已处理并留有
   可复跑证据；但整体仍是 **PARTIAL**，因为 E2 真实 API 仍未验证。最终复核
   应据此给出 PARTIAL/NOT VERIFIED，而不是 PASS。

## 5. 待复核点与下一步

- 最终复核者应重点检查：真实补丁的 before/after 字节、独立 save/get 测试是否
  真的分离、三个 PID、`family` 负向、E1 与 E2 标签、M5 更正后的表述；
- 若 M8 提供真实 `POWERCONTEXT_ACCESS_TOKEN` 和可达服务，只能新增 E2 结果，
  不得重写本轮 E1 或历史 M3 记录；
- 本轮完成后停止，等待 M8 授权；不自行开始平台提交或下一阶段。