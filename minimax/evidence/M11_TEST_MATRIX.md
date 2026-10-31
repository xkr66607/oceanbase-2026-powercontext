# M11 测试矩阵

> 本矩阵只记录 M11 实际执行结果；E2 行明确标记为 **M9 历史证据，M11 未重跑**。
> HEAD：`52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`

## 1. 定点测试

| ID | 测试 | 数量 | 结果 | 证据 |
|---|---|---:|---|---|
| M11-T1 | `tests.unit.test_m7_state_recovery` | 11 | **11/11 OK，exit 0** | [m11_state_tests.txt](m11_state_tests.txt) |
| M11-T2 | `tests.unit.test_m5_evidence_guards` | 26 | **26/26 OK，exit 0** | [m11_m5_tests.txt](m11_m5_tests.txt) |
| M11-T3 | `tests.unit.test_m7_artifact_readback` | 17 | **17/17 OK，exit 0** | [m11_artifact_tests.txt](m11_artifact_tests.txt) |
| M11-T4 | Python full discover | 68 | **68/68 OK，exit 0** | [m11_python_tests.txt](m11_python_tests.txt) |
| M11-T5 | Node full | 10 | **10/10，exit 0** | [m11_node_full.txt](m11_node_full.txt) |
| M11-T6 | Node target | 6 | **6/6，exit 0** | [m11_node_target.txt](m11_node_target.txt) |
| M11-T7 | Node regression | 4 | **4/4，exit 0** | [m11_node_regression.txt](m11_node_regression.txt) |

## 2. P3 验证矩阵

### P3-1 M7 状态恢复

| 检查 | 方法 | 结果 |
|---|---|---|
| expected 独立字面量 | `expected_task_state()` 硬编码 | PASS |
| fetched 独立反序列化 | GET text -> dumps -> loads -> `_deserialize_state` | PASS |
| 正向 record 不来自同一个 GET | `save_record()` 从 M3 POST 请求体 + 独立 identity | PASS |
| 8 个 TaskState 字段负向 | task_id/objective/status/completed/todo/changed_files/verification/context_snapshot | **8/8 PASS** |
| artifact_id 负向传播 | `state_assertions["artifact_get_matches"] = false` | PASS |
| 同源错误负向测试 | 同一错误 GET 对，独立 save baseline 拒绝 | PASS |
| 自比较是否残留于正向 | 代码检查 + 11 个测试 | **否** |

### P3-2 M5 Artifact

| 检查 | 方法 | 结果 |
|---|---|---|
| 旧 record 独立性 | POST body content + literal save identity | PASS |
| GET 独立性 | `copy.deepcopy(fixture["artifact_get"])` | PASS |
| 历史兼容标记 | docstring/类注释 + M11 文档 | PASS |
| 原有负向测试 | 全部保留 | PASS |
| M9 canonical 继续有效 | 17/17 artifact tests | PASS |
| 是否计入 canonical 数量 | 明确不计入；canonical 为 M9 17 个 | PASS |

### P3-3 E1

| 检查 | 方法 | 结果 |
|---|---|---|
| 固定常量不再在 checks | 代码检查 + 新 JSON | PASS |
| 元数据 label | `metadata.service_kind=mock`、`mock_service_not_real_powercontext=true` | PASS |
| 行为检查数量 | 25/25 全 true | PASS |
| 三进程真实执行 | 3 个不同 PID：32872 / 33672 / 41796 | PASS |
| E1 是 mock | `mock_http_service=true`、`real_powercontext_api=false` | PASS |
| 不冒充 E2 | `e2_verified=false`；E2 另列历史证据 | PASS |

## 3. 环境/完整性检查

| 检查 | 结果 | 证据 |
|---|---|---|
| 静态扫描 | 12 test files；weak_total=0；20 docs；doc_secret_hits=0；ok=true | [m11_static_scan.json](m11_static_scan.json) |
| 密钥精确扫描 | `TOKEN_LEN=64`、`TOKEN_HITS=0` | [m11_secret_scan.txt](m11_secret_scan.txt) |
| Markdown 链接 | CHECKED_MARKDOWN=46；BROKEN_LINKS=0 | [m11_links.txt](m11_links.txt) |
| protected 11 文件 | 11/11 匹配 | [m11_protected_hashes.json](m11_protected_hashes.json) |
| M9 manifest 37 文件 | 37/37 匹配 | [m11_protected_hashes.json](m11_protected_hashes.json) |
| M10 报告 | 未改；M11 起始快照记录 | [m11_protected_hashes.json](m11_protected_hashes.json) |
| E2 4 个原始证据 | 4/4 SHA256/bytes 匹配 | [m11_e2_source_hashes.json](m11_e2_source_hashes.json) |
| E2 源文件快照 | 22/22 复算匹配 | [m11_e2_source_hashes.json](m11_e2_source_hashes.json) |

## 4. E2 历史行（不冒充本轮）

| 检查 | 历史结果 | 本轮动作 |
|---|---|---|
| VM 三进程 | init/resume/verify exit 0；12/12；3 PID | 只读核对，未重跑 |
| Windows live `verify_all` | 36/36 PASS；matrix 6/6；exit 0 | 只读核对，未重跑 |
| scope/artifact/revision | `scp_78kcsbcpg6ypfjpz7ebfasvcn5`；`art_0eee...`/`art_8f78...`；rev 1 | 只读核对 |
| digest | `sha256:641d9cb5...`；独立重算一致 | 只读核对 |
| 状态复用 | task-002 引用 task-001 的 prior task/artifact；prepare ready | 只读核对 |
| 原始证据 | `m9_e2/*.json` 与 `m9_e2_three_process.json` | 未改；SHA256 记录在 M11 源码清单 |

**因此：** E2 的 12/12 和 36/36 是 M9 历史结果，不是 M11 重跑结果。M11 只验证了历史证据完整性和源码事后快照。

## 5. 与 M9 的计数差异

| 项目 | M9 历史 | M11 当前 | 解释 |
|---|---|---|---|
| E1 checks | 26/26（含固定常量） | **25/25 + metadata label** | 固定常量移出行为断言；不是删除行为 |
| State recovery | 9 tests | **11 tests** | 新增 changed_files 负向与同源错误负向 |
| M5 guards | 26 tests | **26 tests** | 改为独立 save 基准；数量不变 |
| M9 artifact | 17 tests | **17 tests** | 未改，继续 canonical |
| Python full | 66 | **68** | 上述新增 2 个测试 |
| Node | 10 / 6 / 4 | **10 / 6 / 4** | 目标/冻结测试未改 |

## 6. 判定

| 项目 | 结果 |
|---|---|
| P3-1 | **CLOSED** |
| P3-2 | **CLOSED** |
| P3-3 | **CLOSED** |
| Python full | **PASS 68/68** |
| Node full | **PASS 10/10** |
| E1 | **PASS 25/25 + label** |
| E2 | **PASS（M9 历史，未重跑）** |
| 测试质量 | **PASS** |
| Git 收尾 | **READY（待授权，未执行）** |