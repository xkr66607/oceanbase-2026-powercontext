# M11 复审入口 — P3 最终收尾

> 如果你只读一份文件，先读 [M11_COMPLETION_REPORT.md](M11_COMPLETION_REPORT.md)。
> 本文件给出最短复核路径、证据顺序和明确边界。

## 1. 本轮是什么

M10 判定：

- 代码质量 APPROVE
- 官方六项 6/6 PASS
- E1/E2 PASS
- 测试质量 FAIL（P3-M8-3 残留）
- Git NOT READY

M11 只做三件 P3 收尾：

1. M7 状态恢复测试：独立 save 基线，消除正向自比较。
2. M5 Artifact 旧测试：独立 save 基准，标注历史兼容。
3. E1：固定常量移出行为断言，改为 metadata label。

另补一份 E2 Python 源码的**事后** SHA256 清单。没有改生产逻辑，没有重跑 E2，没有执行 Git 写操作。

## 2. 先看哪几个文件

| 顺序 | 文件 | 看什么 |
|---|---|---|
| 1 | [M11_COMPLETION_REPORT.md](M11_COMPLETION_REPORT.md) | 六问六答、最终判定 |
| 2 | [M11_TEST_MATRIX.md](M11_TEST_MATRIX.md) | 测试/扫描计数与 P3 对应表 |
| 3 | [M11_EXECUTION_LOG.md](M11_EXECUTION_LOG.md) | 实际命令、改动、退出码 |
| 4 | [m11_state_tests.txt](m11_state_tests.txt) | 11/11 状态恢复测试 |
| 5 | [m11_m5_tests.txt](m11_m5_tests.txt) | 26/26 M5 历史兼容测试 |
| 6 | [m11_artifact_tests.txt](m11_artifact_tests.txt) | 17/17 canonical artifact 测试 |
| 7 | [m11_e1_three_process.json](m11_e1_three_process.json) | E1 25/25 + metadata，3 PIDs |
| 8 | [m11_e2_source_hashes.json](m11_e2_source_hashes.json) | 22 个源文件 + 4 个 E2 原始证据 |
| 9 | [m11_protected_hashes.json](m11_protected_hashes.json) | 11 protected + 37 M9 files + M10 快照 |
| 10 | [m11_static_scan.json](m11_static_scan.json) | 静态扫描 |
| 11 | [m11_secret_scan.txt](m11_secret_scan.txt) | 精确 token 扫描 |
| 12 | [m11_links.txt](m11_links.txt) | Markdown 链接检查 |

## 3. 最短复核命令

在 `D:\OceanBase-2026\powercontext-minimax\minimax` 下：

```powershell
.\.venv-seekdb\Scripts\python.exe -B -m unittest tests.unit.test_m7_state_recovery tests.unit.test_m5_evidence_guards tests.unit.test_m7_artifact_readback -v
.\.venv-seekdb\Scripts\python.exe -B -m unittest discover -s tests -t .
.\.venv-seekdb\Scripts\python.exe -B scripts\m7_e1_three_process.py --output evidence\m11_e1_three_process.json
node --test
.\.venv-seekdb\Scripts\python.exe -B scripts\m11_source_hashes.py --output evidence\m11_e2_source_hashes.json
.\.venv-seekdb\Scripts\python.exe -B scripts\m11_static_scan.py --output evidence\m11_static_scan.json
.\.venv-seekdb\Scripts\python.exe -B scripts\check_evidence_links.py
```

## 4. 三个 P3 的验收点

### P3-1

- 正测试 `test_artifact_id_mismatch_fails_recovery` 的 `record` 来自 `save_record()`，不是 `fixture["artifact_get"]`。
- `expected_task_state()` 是字面量；`fetched_task_state()` 只从 GET 反序列化。
- `test_same_source_corruption_is_rejected_by_independent_record` 是负向测试，不是正向自比较。
- 8 个字段负向 + artifact_id 负向 + 同源错误负向 + 正向独立性测试，共 11 个。

### P3-2

- `artifact_record()` 不再接收 `fixture`，content/digest 来自 POST save。
- 模块和类注释明确写“M5 历史兼容，不计入 canonical 独立套件”。
- 全部负向测试保留；M9 的 17 个 artifact 测试仍是 canonical。

### P3-3

- `grep mock_service_not_real_powercontext scripts/m7_e1_three_process.py` 只应出现在 `metadata`，不应出现在 `checks`。
- `m11_e1_three_process.json` 的 `checks` 长度应为 **25**，全 true；`metadata` 独立。
- E1 的 `label`/`mock_http_service`/`real_powercontext_api` 继续说明它是 mock；E2 是历史真实结果。

## 5. 必须保留的边界

- E2 **没有在 M11 重跑**。M11 文档中的 12/12 和 36/36 明确标注为 M9 历史结果。
- `m11_e2_source_hashes.json` 是事后快照，不是 E2 运行时 attestation。
- 旧 `m9_e1_three_process.json` 仍是 26/26，不要把它改成 25；M11 新证据另存。
- M5 历史套件仍出现在 unittest 计数中，但不算 canonical 独立 Artifact GET 测试。
- M9 E2 原始 JSON 未改；M10 报告未改；HEAD 未变。
- 本轮没有 `git add/commit/push`、merge、rebase、tag 或平台提测。

## 6. 当前结论

| 项目 | 结论 |
|---|---|
| P3-1/P3-2/P3-3 | **全部 CLOSED** |
| 测试质量 | **PASS** |
| 官方六项 | **6/6 PASS（本轮未改生产逻辑）** |
| E2 历史证据 | **完整保留** |
| 源码追溯 | **完成，事后快照** |
| Git | **READY（待用户授权，本轮未执行）** |

**下一步：** 由用户授权 Git 收尾；在此之前停止。