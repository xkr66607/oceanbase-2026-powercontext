# M9 测试矩阵

> 本矩阵只记录 M9 当前树实际执行过的命令和结果。历史 M7/M8 的数字保留在各自
> 报告中；M9 用真实仓库路径和独立 artifact 基线取代其两个 P2 的旧证明。

## 1. 分层矩阵

| 层 | 内容 | 是否真实数据库/服务 | M9 结果 | 证据 |
|---|---|---|---|---|
| A | Python `unittest`（内存 adapter + 契约 + 三进程 mock 包装） | 否（E1 包装除外） | **66 tests OK，exit 0** | `m9_python_tests.txt` |
| B | Node 目标 `forecast-cost.test.mjs` | 否；验证 `metrics.mjs` 功能 | **6 pass / 0 fail** | `m9_node_target.txt` |
| C | Node 回归 `metrics.test.mjs` | 否；验证既有行为 | **4 pass / 0 fail** | `m9_node_regression.txt` |
| D | SeekDB 嵌入式真实库（setup/demo/v1→v2/检索） | 是；真实 `pylibseekdb` | **PASS** | `m9_acceptance_live_result.json` |
| E1 | mock HTTP + 3 个独立 OS 进程 | 否；只验证协议/CLI/进程边界 | **26/26 checks，exit 0，3 PIDs** | `m9_e1_three_process.json`（M7 原件保留） |
| E2-VM | 真实 PowerContext + VM 本地 3 进程 | 是；真实 HTTP 服务 | **12/12 assertions，3 PIDs，exit 0** | `m9_e2_three_process.json` |
| E2-Win | 真实 PowerContext + Windows 3 进程 live `verify_all` | 是；真实 HTTP 服务 | **36/36 checks，6/6 matrix，exit 0** | `m9_acceptance_live_result.json` |

**E1 ≠ E2。** E1 的 3 个 PID 不能替代 E2；E2 的结论只来自真实服务证据。

## 2. 新增 artifact 负向/正向测试

测试文件：`tests/unit/test_m7_artifact_readback.py`，共 **17 tests**；
原始命令输出见 `m9_artifact_tests.txt`。
save 侧内容来自 M3 真实 `POST /artifacts` 请求体；GET 是独立 fixture；expected
digest 由测试内独立 canonical JSON 实现计算。

| 编号 | 测试方法 | 场景 | 期望 | M9 |
|---|---|---|---|---|
| a | `test_same_wrong_digest_on_save_and_get_fails` | save/GET 同一个错误 digest | `ok=False`，`content_digest_matches_content=False` | PASS |
| b | `test_save_content_correct_get_content_wrong_fails` | save 内容正确、GET 内容错误 | `ok=False`，`content=False` | PASS |
| c | `test_save_digest_wrong_get_digest_correct_fails` | save digest 错、GET digest 对 | `ok=False`，`content_digest=False` | PASS |
| d | `test_save_correct_get_digest_wrong_fails` | save 对、GET digest 错 | `ok=False`，`content_digest=False` | PASS |
| e | `test_positive_path_passes_with_independent_save_content` | 内容与 digest 都正确 | `ok=True`，所有 checks true | PASS |

保留的负向覆盖：

| 测试 | 断言 |
|---|---|
| `test_wrong_artifact_id_fails` | artifact_id 不一致失败 |
| `test_wrong_scope_id_fails` | scope_id 不一致失败 |
| `test_wrong_family_fails` | family 不一致失败 |
| `test_wrong_revision_fails` | revision 不一致失败 |
| `test_wrong_content_text_fails` | GET content.text 不一致失败 |
| `test_wrong_content_payload_fails` | save payload 不一致失败 |
| `test_wrong_content_digest_fails` | GET digest 不一致失败 |
| `test_save_content_wrong_get_content_correct_fails` | save 内容错误失败（对称覆盖） |
| `test_wrong_family_does_not_hide_other_identity_checks` | 单个失败不掩盖其他通过项 |
| `test_non_object_fails` | GET 非对象失败 |

`evidence_guards.validate_artifact_readback()` 的 checks 现在包含：

```text
fetched_object
artifact_id
scope_id
family
revision
content
content_payload
content_digest_matches_content   # M9 新增
content_digest
```

## 3. 真实 diff 矩阵

| 检查 | 结果 |
|---|---|
| 仓库根由 `git rev-parse --show-toplevel` 解析 | `D:/OceanBase-2026/powercontext-minimax` |
| 目标由 `git ls-files` 确认 | `minimax/examples/target_project/src/metrics.mjs` |
| 新补丁头 | `a/minimax/...` / `b/minimax/...` |
| 新补丁字节/SHA | 6472 / `3bc964d0...` |
| 正向 `--check` | exit 0 |
| 正向 `--numstat` | 1 个文件，121 insertions / 18 deletions |
| 正向 `--stat` | `1 file changed` |
| `Skipped patch` | 未出现 |
| 正向结果 SHA/字节 | `cfe12e3a...` / 10873 |
| 反向 `--check` | exit 0 |
| 反向 `--stat` | `1 file changed, 18 insertions(+), 121 deletions(-)` |
| 反向结果 SHA/字节 | `23fa4a7e...` / 7303 |
| 真实仓库根反向检查 | exit 0，目标 SHA 不变；`m9_real_repo_reverse_check.txt`，`TARGET_UNCHANGED=True` |
| 历史 `m2c_metrics.diff` | 6755 B / `daafaa9f...`，未改 |
| M7 旧补丁 | 6440 B / `417084b4...`，未改 |

M9 脚本的 30 个 checks 全部 true；完整 JSON 见
`m9_patch_roundtrip_result.json`，控制台见 `m9_patch_console.txt`。

## 4. artifact digest 基线矩阵

| 项 | 结果 |
|---|---|
| 真实算法来源 | PowerContext `artifact_readers._content_digest` |
| 算法 | `sha256:` + SHA256(RFC8785 canonical JSON(content)) |
| M3 fixture 复算 | `sha256:8c9041d5...`，与真实 GET 一致 |
| 非 canonical 变体 | 均不匹配（仅 text、未排序、忽略 creation、默认 JSON、BOM） |
| save 基线 | M3 `m3_pc_resume.json` 的 POST 请求体 |
| save 响应 | 独立字面量（scope/artifact/family/revision） |
| expected digest | 测试内独立实现计算 |
| fetched digest | 独立 GET fixture，且 guard 再与 fetched content 的 canonical hash 比较 |
| 同一错误 digest 两侧 | **必须失败**（a） |
| 正确 digest + 正确内容 | **通过**（e） |

## 5. 官方六项（live `verify_all.py`）

证据：`m9_acceptance_live_result.json`，`overall=PASS`，`exit_code=0`，
36/36 checks PASS。

| 官方项 | 状态 | M9 依据 |
|---|---|---|
| 1 能够运行 | PASS | Python 3.12.9 / Node v24.15.0 / 依赖 / SeekDB demo |
| 2 MiniMax 实际参与 | PASS | 45 messages、MiniMax-M3.1-Flash、18 tool turns、2 target edits |
| 3 上下文正确 | PASS | v2 bundle、code/test 证据、v2-only 检索 |
| 4 数据库实际参与 | PASS | 真实 `pylibseekdb`、`COSINE_DISTANCE` 3 条 |
| 5 状态能够复用 | PASS | 真实 PowerContext 3 进程，init/resume/verify exit 0/0/0 |
| 6 代码修改有效 | PASS | Node 10/6/4 全绿；target SHA 不变 |

矩阵结果：**6 PASS / 0 PARTIAL / 0 FAIL / 0 NOT VERIFIED**。

无 token 的本地边界运行（`m9_acceptance_result.json`）是
`PARTIAL / exit 2`，仅说明本机未配置 token；不是 M9 最终矩阵。

## 6. 检查项黑名单/白名单

| 闸门 | 规则 | M9 结果 |
|---|---|---|
| 弱断言 | 不允许 `skip` / `only` / `todo` / 恒真断言 | 0 |
| 测试删除 | 不删除历史测试、不降低断言 | 遵守；Python 60→66 |
| 目标源码 | 不得改写目标源码来变绿 | `metrics.mjs` SHA 未变 |
| 冻结测试 | 不得改写目标/回归测试 | 两个测试 SHA 未变 |
| 规格 | 不得改写 v1/v2 | 两个规格 SHA 未变 |
| diff | 不得改写历史 diff | `m2c_metrics.diff` SHA 未变 |
| 结论 | 不得把 E1 写成 E2、不得把 PARTIAL 写成 PASS | 分离记录；live 证据单独保存 |
| 凭据 | 不得打印/持久化 token | 精确 token 扫描 0 hits |

## 7. 运行命令

```powershell
# Python 全量
.\.venv-seekdb\Scripts\python.exe -B -m unittest discover -s tests -t . -v

# Node（在 examples\target_project）
node --test
node --test tests\forecast-cost.test.mjs
node --test tests\metrics.test.mjs

# 真实 diff
.\.venv-seekdb\Scripts\python.exe -B scripts\m9_patch_roundtrip.py

# E1 mock（不是 E2）
.\.venv-seekdb\Scripts\python.exe -B scripts\m7_e1_three_process.py

# 无 token 边界：预期 PARTIAL / exit 2
.\.venv-seekdb\Scripts\python.exe -B scripts\verify_all.py --output evidence\m9_acceptance_result.json

# 有真实服务与 token 时：预期 PASS / exit 0、36 checks、6/6
.\.venv-seekdb\Scripts\python.exe -B scripts\verify_all.py --require-powercontext --output evidence\m9_acceptance_live_result.json
```

E2 的 token 注入方式见 `M9_EXECUTION_LOG.md`；本矩阵不记录任何 token 值。

## 8. 与 M7/M8 的差异

| 项 | M7 | M9 |
|---|---|---|
| 真实 diff 路径 | `a/examples/...` + 合成单文件仓库 | `a/minimax/...` + 完整实际布局 copy |
| artifact 基线 | GET content + GET digest 复制 | 真实 POST 请求内容 + 独立 canonical digest |
| 同一错误 digest | 通过（缺陷） | 失败（新增 `content_digest_matches_content`） |
| Python 测试 | 60 | 66 |
| E2 | NOT VERIFIED（无 token） | PASS（真实服务，VM + Windows 两条证据） |
| 官方六项 | PARTIAL | PASS（6/6） |

M8 报告仍然保留为历史裁决；M9 不删除、不篡改其 P2 记录，只在其后提供修复
证据。P3-M8-3 仍是 M10 复核的残留项。