# M11 执行日志 — 最终 P3 定点整改

> 本轮授权范围：仅关闭 M10 指出的 P3-1/P3-2/P3-3，并补充 E2 Python 源码事后哈希清单。
> 未修改生产逻辑、`metrics.mjs`、MiniMax 原始会话、冻结 Node 测试、v1/v2 规格、原始历史 diff、M4/M6/M8/M10 审核报告、M9 E2 原始运行证据。
> HEAD：`52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`；分支：`minimax/sdd-context`。
> 执行时间：2026-10-31 20:37–21:00 +08:00。

## 1. 基线

```text
HEAD      52f5f60f08cf7eeda54abcb63cd60d0ca14a2816
branch    minimax/sdd-context
tracked   git diff --name-only            -> empty
staged    git diff --cached --name-only   -> empty
```

本轮未执行 `git add`、`git commit`、`git push`、`merge`、`rebase`、`tag`；未提交比赛平台；未操作其他赛题目录；未重启或停止 VM PowerContext。

本次写入范围：

- `tests/unit/test_m7_state_recovery.py`
- `tests/unit/test_m5_evidence_guards.py`
- `scripts/m7_e1_three_process.py`
- `scripts/m11_source_hashes.py`（新增，证据工具）
- `scripts/m11_static_scan.py`（新增，证据工具）
- `evidence/m11_*`（新增运行/核对证据）
- `evidence/M11_*.md`（四份新文档）

历史 M9 E2 原始文件未改；M10 报告未改。

## 2. P3-1：M7 状态恢复测试

### 2.1 修改

文件：[tests/unit/test_m7_state_recovery.py](../tests/unit/test_m7_state_recovery.py)

- `expected_task_state()` 保持独立 `TaskState` 字面量。
- `fetched_task_state()` 仍只从 GET fixture 读取，再经 `json.dumps` / `json.loads` / `_deserialize_state` 得到新对象。
- 新增 `independent_digest()`、`load_save_content()`、`save_record()`：
  - `save_record()` 的 artifact content 来自 M3 实际 `POST /artifacts` 请求体；
  - identity 来自独立的 `SAVE_RESPONSE` 字面量；
  - expected digest 由测试自身计算，不复制 GET digest；
  - 服务端补的 `creation: null` 显式补齐。
- `test_artifact_id_mismatch_fails_recovery` 的 `record` 改为 `self.artifact_record`；`good` 仍是单独的 GET 对象。
- 新增 `test_same_source_corruption_is_rejected_by_independent_record`：构造一一对应的“同源错误数据”，证明独立 save 基线会拒绝它。
- 新增 `test_changed_files_mismatch_fails`，补齐 `changed_files` 字段负向测试；原有字段负向测试全部保留。

### 2.2 测试结果

```text
COMMAND  .venv-seekdb\Scripts\python.exe -B -m unittest tests.unit.test_m7_state_recovery -v
EXIT     0
RESULT   Ran 11 tests ... OK
```

11 个测试为：

1. `test_expected_and_fetched_are_independent_and_equal`
2. `test_task_id_mismatch_fails`
3. `test_objective_mismatch_fails`
4. `test_status_mismatch_fails`
5. `test_completed_mismatch_fails`
6. `test_todo_mismatch_fails`
7. `test_changed_files_mismatch_fails`
8. `test_verification_mismatch_fails`
9. `test_context_snapshot_mismatch_fails`
10. `test_artifact_id_mismatch_fails_recovery`
11. `test_same_source_corruption_is_rejected_by_independent_record`

其中 8 个 TaskState 字段负向测试 + 1 个 artifact_id 负向 + 2 个独立/同源测试。

日志：[m11_state_tests.txt](m11_state_tests.txt)

## 3. P3-2：M5 Artifact 旧测试

### 3.1 修改

文件：[tests/unit/test_m5_evidence_guards.py](../tests/unit/test_m5_evidence_guards.py)

- 模块 docstring 明确标注：`ArtifactReadbackTests` 是 M5 历史兼容套件，不是 canonical 独立 Artifact GET 套件。
- `artifact_record()` 改为无 fixture 参数，content 来自 M3 真实 POST 请求体，identity 来自独立 `SAVE_RESPONSE` 字面量，digest 由本地 `independent_digest()` 计算。
- `setUp` 的 `fetched` 仍是独立深拷贝的 GET fixture。
- `test_real_artifact_readback_passes` 先断言 record 与 save content/digest 的关系，再做 guard 正向；不再使用 GET 构造 record。
- 原有负向测试全部保留（wrong artifact id/scope/revision/digest、missing digest、wrong content、wrong payload、non-object）。

### 3.2 测试结果

```text
COMMAND  .venv-seekdb\Scripts\python.exe -B -m unittest tests.unit.test_m5_evidence_guards -v
EXIT     0
RESULT   Ran 26 tests ... OK
```

M9 canonical 独立套件仍存在且继续有效：

```text
COMMAND  .venv-seekdb\Scripts\python.exe -B -m unittest tests.unit.test_m7_artifact_readback -v
EXIT     0
RESULT   Ran 17 tests ... OK
```

日志：[m11_m5_tests.txt](m11_m5_tests.txt)、[m11_artifact_tests.txt](m11_artifact_tests.txt)

## 4. P3-3：E1 固定常量

### 4.1 修改

文件：[scripts/m7_e1_three_process.py](../scripts/m7_e1_three_process.py)

- 从 `checks` 字典删除：
  `"mock_service_not_real_powercontext": True`
- 在成功/异常返回的顶层增加 `metadata`：

```json
{
  "service_kind": "mock",
  "mock_service_not_real_powercontext": true,
  "e2_required_for_real_service": true
}
```

- 顶层已有 `mock_http_service: true`、`real_powercontext_api: false`、`e2_verified: false` 继续作为 E1 的明确标签。
- 三进程运行、mock HTTP 请求、状态文件、artifact 往返逻辑未改。
- `checks` 由 26 项变为 **25 项行为检查**；第 26 项不再计入行为断言，而是 metadata label。没有删除任何行为检查。
- 历史 [m9_e1_three_process.json](m9_e1_three_process.json) 仍保留 26/26 的旧记录，不覆盖、不改写。

### 4.2 重跑 E1

```text
COMMAND  .venv-seekdb\Scripts\python.exe -B scripts/m7_e1_three_process.py --output evidence/m11_e1_three_process.json
EXIT     0
RESULT   ok=true, layer=E1, checks=25/25 true
PIDS     32872 / 33672 / 41796（3 个不同 PID）
SCOPE    scp_m7_e1_001
LABEL    CLI/protocol integration test with mock HTTP service
META     service_kind=mock; mock_service_not_real_powercontext=true
```

`m11_e1_three_process.json` 的 25 个 checks 全为 true；`metadata` 独立于 checks。E1 仍然是 mock，E2 才是真实 PowerContext。

原始 console：[m11_e1_console.txt](m11_e1_console.txt)

## 5. E2 Python 源码事后哈希

### 5.1 新增工具

文件：[scripts/m11_source_hashes.py](../scripts/m11_source_hashes.py)

用途：在 M9 E2 运行之后生成源码快照，不触碰 E2 原始 JSON，也不声称是运行时 attestation。

覆盖：

- E2 入口：`scripts/m3_powercontext_roundtrip.py`
- E2 guard 依赖：`scripts/evidence_guards.py`
- 全部 `context_module/**/*.py`（20 个文件）

输出：[m11_e2_source_hashes.json](m11_e2_source_hashes.json)

### 5.2 结果

```text
COMMAND  .venv-seekdb\Scripts\python.exe -B scripts/m11_source_hashes.py --output evidence/m11_e2_source_hashes.json
EXIT     0
SOURCES  22
E2_RAW   4（m9_e2_three_process.json + m9_e2/m3_pc_init|resume|verify.json）
GIT_HEAD 52f5f60f...
OK       true
```

清单每条包含：

- 相对路径
- 字节数
- SHA256
- role
- 生成时间
- 与 M9 E2 原始证据的 path/bytes/SHA256 关联

再次独立复算：22/22 source 和 4/4 E2 evidence 均匹配。

**明确声明：** 这是事后源码快照，不是 E2 运行时记录；`m9_e2` 原始结果没有被修改，也没有声称当时写入过这些哈希。

## 6. 测试/扫描矩阵

| 检查 | 命令 | 结果 |
|---|---|---|
| State recovery | `python -B -m unittest tests.unit.test_m7_state_recovery -v` | **11/11 OK** |
| M5 guards | `python -B -m unittest tests.unit.test_m5_evidence_guards -v` | **26/26 OK** |
| M9 artifact canonical | `python -B -m unittest tests.unit.test_m7_artifact_readback -v` | **17/17 OK** |
| Python full | `python -B -m unittest discover -s tests -t .` | **68/68 OK，exit 0** |
| Node full | `node --test` | **10/10，exit 0** |
| Node target | `node --test tests/forecast-cost.test.mjs` | **6/6** |
| Node regression | `node --test tests/metrics.test.mjs` | **4/4** |
| E1 | `python -B scripts/m7_e1_three_process.py --output ...` | **25/25 + label，exit 0** |
| Static | `python -B scripts/m11_static_scan.py --output evidence/m11_static_scan.json` | **12 tests, weak_total=0, 20 docs, doc_secret_hits=0, ok=true** |
| Secret | `.venv-seekdb\Scripts\python.exe -B D:\tmp\m9_secret_scan.py` | **TOKEN_LEN=64，TOKEN_HITS=0** |
| Links | `python -B scripts/check_evidence_links.py` | **CHECKED_MARKDOWN=46，BROKEN_LINKS=0** |
| Protected | M9 manifest + M11 复核 | **11/11 protected；37/37 M9 files** |
| E2 | 历史证据只读核对 | **不重跑；12/12 与 36/36 均为 M9 历史结果** |

Python full 日志：[m11_python_tests.txt](m11_python_tests.txt)。
Node full 日志：[m11_node_full.txt](m11_node_full.txt)。

## 7. 受保护文件与历史证据

- M9 `m9_evidence_hashes.json` 的 11 个 protected 文件全部匹配。
- M9 `m9_files` 的 37 个文件全部匹配；`scripts/m7_static_scan.py` 未改，避免破坏 M9 历史清单。
- `evidence/m9_e2_three_process.json` 和 `evidence/m9_e2/*.json` 的 SHA256 与 M11 源码清单中的 E2 evidence 记录一致。
- M10 报告未改；其当前 SHA256 记录在 [m11_protected_hashes.json](m11_protected_hashes.json) 的 `m10_report` 字段（该字段是 M11 起始快照，不是 M10 之前的旧哈希）。
- `metrics.mjs`、冻结 Node 测试、v1/v2 规格、原始 diff、`messages.jsonl` 未改。

## 8. 未做事项

- 未重新运行 E2（按授权：不修改生产逻辑/E2 服务代码）。
- 未重新生成 M9 E2 原始 JSON。
- 未修改 M9 的 26/26 E1 历史文件；M11 E1 另存为 `m11_e1_three_process.json`。
- 未执行任何 Git 写操作。
- 未提交比赛平台，未修改其他赛题目录。

## 9. 结束状态

```text
HEAD      52f5f60f08cf7eeda54abcb63cd60d0ca14a2816
branch    minimax/sdd-context
tracked   empty
staged    empty
untracked 245（全部位于 minimax/；其他赛题目录 0）
Git write 0
```

M11 的 P3-1/P3-2/P3-3 修复和源码追溯证据已生成；等待用户审查并授权 Git 收尾。最终状态以本日志末尾的 Git 核对和 M11 完成报告为准。