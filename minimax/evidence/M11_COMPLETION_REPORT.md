# M11 完成报告 — P3 最终收尾

> 报告性质：M11 定点整改完成报告。除本轮指定测试/脚本/证据和四份 M11 文档外，未修改其它文件。
> HEAD：`52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`（未变）
> 分支：`minimax/sdd-context`
> 完成时间：2026-10-31 20:50 +08:00

## 0. 六问六答

| 问题 | 回答 |
|---|---|
| **三个 P3 是否全部关闭？** | **是。** P3-1、P3-2、P3-3 均已定点修复，分别有 11/11、26/26、25/25+label 的证据。 |
| **是否仍有自比较测试？** | **没有遗留的正向自比较。** 三个 P3 目标中的正向路径均使用独立 save 基线或独立 expected 字面量；新增的同源错误测试是**负向测试**，故意构造同源错误数据并断言独立基线拒绝它。 |
| **E1 元数据是否不再冒充行为断言？** | **是。** 固定常量已从 `checks` 移到 `metadata`；E1 现在是 **25 个行为检查 + 1 个明确 label**，不是 26 个行为断言。旧 M9 的 26/26 文件保留为历史。 |
| **E2 历史证据是否完整保留？** | **是。** 没有重跑 E2，没有修改 `m9_e2` 原始 JSON；4 个 E2 原始文件的 SHA256 记录在 M11 源码清单中并与当前文件一致。 |
| **Python 源码哈希是否完成追溯？** | **是（事后快照）。** 22 个 E2 相关 Python 源文件 + 4 个 E2 原始证据均有路径、大小、SHA256、生成时间和关联说明；明确不是运行时记录。 |
| **是否具备 Git 收尾条件？** | **条件具备，待用户授权。** P3 已关闭、测试和证据检查通过；本轮未做任何 Git 写操作。 |

## 1. 代码改动

只改了三个目标：

| 文件 | 改动 | 生产逻辑 |
|---|---|---|
| [tests/unit/test_m7_state_recovery.py](../tests/unit/test_m7_state_recovery.py) | 独立 save record、独立 expected 字面量、同源错误负向测试、补 `changed_files` 负向 | 无 |
| [tests/unit/test_m5_evidence_guards.py](../tests/unit/test_m5_evidence_guards.py) | 旧正向测试改为独立 POST save 基准；标注历史兼容；保留全部负向 | 无 |
| [scripts/m7_e1_three_process.py](../scripts/m7_e1_three_process.py) | 固定常量从 `checks` 移到 `metadata` label | 无；三进程逻辑未改 |

新增证据工具：

- [scripts/m11_source_hashes.py](../scripts/m11_source_hashes.py)
- [scripts/m11_static_scan.py](../scripts/m11_static_scan.py)

没有修改 `metrics.mjs`、冻结 Node 测试、v1/v2 规格、原始历史 diff、MiniMax `messages.jsonl`、M4/M6/M8/M10 报告、M9 E2 原始结果或 PowerContext 服务源码。

## 2. P3-1 — M7 状态恢复

### 2.1 修复要点

`test_artifact_id_mismatch_fails_recovery` 原来的 `record` 与 `good` 都来自同一个 `fixture["artifact_get"]`，`good_check` 是正向自比较。

现在：

- `expected_task_state()` 是独立 `TaskState` 字面量；
- `fetched_task_state()` 只读取 GET，再独立序列化/反序列化；
- `save_record()` 的 content 来自 M3 实际 `POST /artifacts` 请求体；
- identity 来自独立 `SAVE_RESPONSE` 字面量；
- `content_digest` 由测试自身从 save content 计算；
- record 与 fetched 不再来自同一个 fixture。

新增 `test_same_source_corruption_is_rejected_by_independent_record`：

- 构造同一 GET 派生的、内容与 digest 自洽但错误的 record/fetched 对；
- 断言独立 save digest 与它不同；
- 断言 `validate_artifact_readback(self.artifact_record, wrong)` 为 false，且 content/content_payload/content_digest 三项为 false；
- 同时断言 wrong 数据的 `content_digest_matches_content` 仍为 true，说明旧式自比较为何会误通过。

### 2.2 结果

```text
Ran 11 tests ... OK
EXIT=0
```

8 个 TaskState 字段负向全部保留，另加 `changed_files`；artifact_id 负向仍通过 `state_assertions` 传播。日志：[m11_state_tests.txt](m11_state_tests.txt)。

## 3. P3-2 — M5 Artifact 旧测试

### 3.1 修复要点

- 模块 docstring 标注 `ArtifactReadbackTests` 是 M5 历史兼容套件，**不计入** canonical 独立 Artifact GET 行为测试数量。
- `artifact_record()` 不再从 `fixture["artifact_get"]` 取 content/digest；content 来自 M3 `POST /artifacts` 请求体，identity 来自独立字面量。
- `self.fetched` 仍是独立深拷贝的 GET fixture。
- `test_real_artifact_readback_passes` 先证明 record 来自 save content/digest，再校验 guard 正向。
- 原有所有负向测试保留，不删除。

### 3.2 结果

```text
M5 suite:        Ran 26 tests ... OK
M9 canonical:    Ran 17 tests ... OK
```

M9 的 17 个独立 artifact 测试仍是 canonical 证据；M5 的 26 个测试只是历史兼容覆盖。日志：[m11_m5_tests.txt](m11_m5_tests.txt)、[m11_artifact_tests.txt](m11_artifact_tests.txt)。

## 4. P3-3 — E1 固定常量

### 4.1 修复要点

`checks` 中删除固定 `"mock_service_not_real_powercontext": True`，不再参与 `all(checks.values())`。成功和异常返回都增加：

```json
"metadata": {
  "service_kind": "mock",
  "mock_service_not_real_powercontext": true,
  "e2_required_for_real_service": true
}
```

顶层 `mock_http_service=true`、`real_powercontext_api=false`、`e2_verified=false` 继续明确 E1 是 mock。

### 4.2 重跑结果

```text
ok=true
layer=E1
checks=25/25 true
metadata.service_kind=mock
metadata.mock_service_not_real_powercontext=true
PIDs 32872 / 33672 / 41796（3 个不同 PID）
```

E1 仍然只验证 mock；E2 的真实 PowerContext 结果没有重跑，也没有被冒充为 M11 执行结果。

## 5. E2 历史证据与源码追溯

### 5.1 不改历史

- `evidence/m9_e2_three_process.json`
- `evidence/m9_e2/m3_pc_init.json`
- `evidence/m9_e2/m3_pc_resume.json`
- `evidence/m9_e2/m3_pc_verify.json`

没有重写；4 个文件的 SHA256/大小记录在 [m11_e2_source_hashes.json](m11_e2_source_hashes.json) 的 `e2_evidence` 中，独立复算一致。

### 5.2 源码快照

新增 [scripts/m11_source_hashes.py](../scripts/m11_source_hashes.py)，输出：

- 22 个 Python 源文件；
- E2 入口 `scripts/m3_powercontext_roundtrip.py`；
- guard 依赖 `scripts/evidence_guards.py`；
- 全部 `context_module/**/*.py`（20 个）；
- 4 个 M9 E2 原始证据；
- 每条含路径、bytes、SHA256、role、生成时间。

**边界：** 这是 2026-10-31 12:41 UTC 事后生成的快照，不是 E2 运行时内嵌的源码哈希；它提高可追溯性，但不改变 M10 已指出的“E2 无运行时源码 attestation”这一历史事实。

## 6. 测试与检查结果

| 检查 | 结果 | 状态 |
|---|---|---|
| State recovery | 11/11 OK，exit 0 | PASS |
| M5 guards | 26/26 OK，exit 0 | PASS |
| M9 artifact canonical | 17/17 OK，exit 0 | PASS |
| Python full | 68/68 OK，exit 0 | PASS |
| Node full | 10/10，exit 0 | PASS |
| Node target | 6/6，exit 0 | PASS |
| Node regression | 4/4，exit 0 | PASS |
| E1 | 25/25 + label，exit 0，3 PIDs | PASS |
| E2 | 历史 12/12 + live 36/36，本轮未重跑 | PASS（历史） |
| Static scan | 12 test files；weak_total=0；20 docs；doc_secret_hits=0；ok=true（[m11_static_scan.json](m11_static_scan.json)） | PASS |
| Secret scan | `TOKEN_LEN=64`；`TOKEN_HITS=0`（[m11_secret_scan.txt](m11_secret_scan.txt)） | PASS |
| Link check | CHECKED_MARKDOWN=46；BROKEN_LINKS=0（[m11_links.txt](m11_links.txt)） | PASS |
| Protected | 11/11 + M9 37/37 | PASS |

> 静态/密钥/链接的最终数字以对应证据文件为准；本报告最后更新时写入实际结果。

## 7. 是否仍有自比较？

严格区分：

- **P3 目标正向路径：没有。** state recovery 的 record 来自 POST save，M5 record 来自 POST save，artifact canonical suite 来自 POST save。
- **M9 artifact 17 个测试：没有。** `record_from_save` 与 `load_get_response` 独立，`content_digest_matches_content` 还会重算 GET 内容。
- **新增同源错误测试：是负向测试。** 它故意让 record/fetched 来自同一错误数据，然后断言独立 save baseline 拒绝；这不是把自比较当作正向证据。
- **TaskState 负向测试中的 `deepcopy(self.expected)`：** 只用于制造单字段错误，不是正向相等证明；正向用独立 literal + 反序列化 fetched。

因此可以回答：**没有遗留的 P3 正向自比较；测试质量不再因 P3-M8-3 判 FAIL。**

## 8. 最终结论

| 项目 | 判定 |
|---|---|
| P3-1 | **CLOSED** |
| P3-2 | **CLOSED** |
| P3-3 | **CLOSED** |
| 测试质量 | **PASS** |
| 官方六项 | **6/6 PASS（本轮未改生产逻辑）** |
| E2 历史证据 | **完整保留，未重跑** |
| 源码追溯 | **完成（事后快照，非运行时）** |
| Git 收尾条件 | **READY（待授权；本轮未执行）** |

**最终建议：** 可以进入 Git 收尾流程；由用户授权后另行执行 `git add/commit`。本轮不提交、不推送、不提测，HEAD 保持 `52f5f60f...`。

## 9. 仍未消除的边界

1. E2 的源码哈希是事后快照，不是运行时 attestation；M10 的该条证据缺口仍如实保留。
2. E2 依赖外部 PowerContext 1.4.0 与 VM 凭据；未做 Docker clean-machine 验证。
3. M9 历史 E1 JSON 仍记录 26/26；M11 新 JSON 记录 25/25 + label，两者不可混写。
4. M5 `ArtifactReadbackTests` 仍存在于 unittest 计数中，但已明确标注历史兼容，不属于 canonical 独立套件。
5. 未修改 M0～M10 的既有报告和历史结论；M11 报告是对它们的追加，不是覆盖。