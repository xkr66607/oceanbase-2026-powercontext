# M9 完成报告：最终收尾整改

> **结论：M9 整改完成。** M8 的两个 P2 已用真实仓库路径和独立 artifact
> 基线修复；A/B/C/D/E1/E2 全部通过；官方六项在 live `verify_all.py` 中为
> **6 PASS / 0 PARTIAL / 0 FAIL / 0 NOT VERIFIED**。项目现在**可以进入 M10
> 最终独立复核**，但尚未进行 Git 收尾或平台提交，不能表述为“已提交/已获奖”。

## 1. 一页结论

| 问题 | 结论 |
|---|---|
| 真实 diff 在实际仓库路径上通过了吗？ | **是**。`m9_metrics_roundtrip.diff` 使用 `a/minimax/...`，在真实仓库布局 copy 上正向应用恰好 1 个文件、无 `Skipped patch`，after SHA 为 `cfe12e3a...`；反向恢复 before `23fa4a7e...`。 |
| artifact digest 有独立可信基线吗？ | **有**。expected digest 来自 M3 的真实 `POST /artifacts` 请求内容，独立按 PowerContext 的 RFC 8785 canonical JSON 算法计算，不再从 GET fixture 复制。 |
| 五个新增负向测试都通过吗？ | **是**。a–e 全部通过；其中“save/GET 同一错误 digest”会因 `content_digest_matches_content` 失败。 |
| E1 通过了吗？ | **是**。mock 三进程 26/26 checks，exit 0；E1 仍只是 mock。 |
| E2 真的通过了吗？ | **是**。真实 PowerContext 上完成了两种独立验证：VM 本地 3 进程（12/12，PIDs 36568/36621/36680）和 Windows 3 进程 live `verify_all`（36/36，六项 6/6）。 |
| 官方六项最终状态？ | **6 PASS / 0 PARTIAL / 0 FAIL / 0 NOT VERIFIED**，`overall=PASS`、`exit 0`。 |
| 可以进入最终独立复核吗？ | **可以**。证据链完整，剩余边界已列明；但没有 Git 收尾/平台提交，应在 M10 复核后再决定。 |

## 2. M8 P2 的关闭方式

### 2.1 P2-M8-1：真实仓库路径

M8 指出的问题不是“补丁内容错了”，而是“证明路径不对”：

- M7 补丁头是 `a/examples/...`；
- 实际 Git 工作树路径是 `minimax/examples/...`；
- M7 的隔离应用在只有单文件的合成仓库中完成，即使 `git apply` 不报错，
  也不能证明实际路径可应用。

M9 的修复：

1. 用 `git rev-parse --show-toplevel` 和 `git ls-files` 解析**实际路径**；
2. 保留历史 `m2c_metrics.diff` 原始字节，只生成新的
   `m9_metrics_roundtrip.diff`，头为 `a/minimax/...`；
3. 将**完整实际仓库布局**复制到临时目录（排除 `.git`/venv/data/cache），
   在 copy 中预置反向重建的 before 源码；
4. 在 copy 根目录执行 `git apply --check/--stat/--numstat/apply`，断言：
   - 恰好 1 个文件变化；
   - 输出中不存在 `Skipped patch`；
   - 结果为 10873 字节、`cfe12e3a...`；
5. 反向应用同一补丁，断言恢复为 7303 字节、`23fa4a7e...`；
6. 另在实际仓库根做 `git apply --reverse --check/--stat`（只检查，不改源文件），
   同样 exit 0、1 file changed，检查后目标 SHA 不变。

证据：`m9_patch_roundtrip_result.json`（30/30 checks）、
`m9_patch_console.txt`、`m9_metrics_roundtrip.diff`、
`m9_real_repo_reverse_check.txt`（实际仓库根反向检查 `TARGET_UNCHANGED=True`）。

**这不是用合成路径证明实际仓库路径。** 合成 copy 只用于在完整实际布局内做
可写试验；真实仓库根的反向检查是对实际路径的独立确认。

### 2.2 P2-M8-2：artifact 内容与 digest 自比较

M8 指出的漏洞是：M7 测试从 GET fixture 取 `content.text` 和
`content_digest`，再构造 save record；如果两侧都换成同一个错误 digest，
旧 guard 只做字符串相等，仍会通过。

M9 的修复分三层：

1. **独立基线**：save 记录内容来自 M3 真实 `POST /artifacts` 请求体
   （`m3_pc_resume.json`），不是 GET；save response 的身份字段使用独立字面量。
2. **独立算法**：按 PowerContext 1.4.0 `artifact_readers._content_digest` 的
   RFC 8785 canonical JSON + SHA256 实现；用 M3 真实 GET 内容复算，得到与
   fixture 相同的 `sha256:8c9041d5...`。
3. **独立内容校验**：guard 新增
   `content_digest_matches_content = actual_digest == canonical_digest(fetched.content)`。
   因此“两侧同一个错误 digest”也会失败。

`tests/unit/test_m7_artifact_readback.py` 从 11 个测试扩展为 17 个；新增的
a–e 五个 M9 负向/正向测试全部通过。完整 Python 套件 66/66 OK。

### 2.3 P3-M8-3 的处理边界

M8 还记录了 P3-M8-3（M7 中若干残留弱自比较测试）。M9 的任务边界是两个
**P2** 缺陷，没有把 P3 全部重写；`test_m7_state_recovery.py` 仍保留历史
构造方式。它是一个已记录的残留风险，不应被本报告表述为“所有 M8 问题均已
修复”。P2-M8-1/P2-M8-2 已关闭；P3 保留在 M10 复核范围。

## 3. 官方六项最终状态

来自 `evidence/m9_acceptance_live_result.json`（`verify_all.py`，真实服务 +
本地三个独立 Python 进程）：

| 官方项 | 状态 | 证据 |
|---|---|---|
| 1 能够运行 | **PASS** | Python 3.12.9、Node v24.15.0、依赖导入、`pip check`、SeekDB demo |
| 2 MiniMax 实际参与 | **PASS** | 45 条消息、MiniMax-M3.1-Flash、18 个 tool turns、25 个 parts、2 次目标 edit |
| 3 上下文正确 | **PASS** | v2 bundle、code/test 证据、v2-only 检索 |
| 4 数据库实际参与 | **PASS** | 真实 `pylibseekdb`，`COSINE_DISTANCE` 距离 `0.487053/0.501316/0.508576` |
| 5 状态能够复用 | **PASS** | 真实 PowerContext 三进程 init/resume/verify，12/12 assertions |
| 6 代码修改有效 | **PASS** | Node 目标 6/6、回归 4/4、全量 10/10；目标文件仍为 `cfe12e3a...` |

`overall=PASS`，`exit_code=0`，36/36 checks PASS。

无 token 的本地运行仍保留为 `m9_acceptance_result.json`：
`overall=PARTIAL`、exit 2、PowerContext 项 `NOT VERIFIED`。这是**环境边界
证据**，不是 E2 的最终结论；最终 E2 使用 live 运行证据。

## 4. E2 证据与 E1 的区别

### 4.1 E2 的两条真实证据

**证据 A：VM 本地三进程**

- `m9_e2_three_process.json`
- 3 个不同 PID：36568、36621、36680
- 全部 exit 0
- 12/12 verify assertions
- artifact checks 9/9，包括 `content_digest_matches_content`
- 独立复算 digest 与 GET 的 digest 一致
- 下一任务上下文 `ready`，同时包含 task-001/task-002

**证据 B：Windows 三进程 + live `verify_all`**

- `m9_acceptance_live_result.json` / `m9_verify_live_console.txt`
- init/resume/verify exit 0/0/0
- 36/36 checks PASS
- 官方六项 6/6 PASS

两次都访问真实的 PowerContext HTTP API；不是 mock。token 只在子进程环境中
使用，未写入命令、日志、报告或仓库。

### 4.2 E1 不是 E2

E1 使用 `m7_mock_powercontext.py` 的本地 mock HTTP 服务，三个 PID 只证明
CLI/协议/进程边界；它不能证明真实服务的鉴权、持久化或跨进程行为。M9 重跑
E1 26/26 通过，但 E2 的结论只来自上面两条真实证据。

## 5. 测试与检查汇总

| 检查 | 结果 | 证据 |
|---|---|---|
| Python 全量 | 66 tests OK，exit 0 | `m9_python_tests.txt` |
| Node 全量 | 10 pass / 0 fail | `m9_node_full.txt` |
| Node 目标 | 6 pass / 0 fail | `m9_node_target.txt` |
| Node 回归 | 4 pass / 0 fail | `m9_node_regression.txt` |
| artifact 单元测试 | 17 tests OK（含 a–e） | `m9_artifact_tests.txt`、`m9_python_tests.txt` |
| E1 mock 三进程 | 26/26 true，exit 0，3 PIDs | `m9_e1_three_process.json`（M7 原件保留） |
| E2 VM 三进程 | 12/12，3 PIDs，exit 0 | `m9_e2_three_process.json` |
| E2 Windows live | 36/36，6/6，exit 0 | `m9_acceptance_live_result.json` |
| 真实 diff | 30/30 true，exit 0 | `m9_patch_roundtrip_result.json` |
| 静态弱化扫描 | 12 个测试文件 0 个 skip/only/todo/弱断言；15 个文档 0 真实 secret（2 个历史占位符） | `m9_static_scan.txt` |
| 精确 token 扫描 | 0 hits | 本报告 §7 |
| Markdown 链接 | 0 broken | `m9_link_check_console.txt` |
| 编译/语法 | Python/Node/PowerShell 均 exit 0 | `m9_python_compile.txt`、`m9_node_syntax.txt`、`m9_powershell_parse.txt` |

## 6. 修改与未修改

### 修改

```text
scripts/evidence_guards.py
scripts/m7_mock_powercontext.py
scripts/m7_static_scan.py
tests/unit/test_m7_artifact_readback.py
README.md
```

### 新增

```text
scripts/m9_patch_roundtrip.py
scripts/m9_evidence_hashes.py
evidence/M9_*.md（本组四份）
evidence/m9_*（diff、JSON、console、原始 E2 API 输出）
```

### 未修改

- `examples/target_project/src/metrics.mjs`（仍是 `cfe12e3a...`）；
- 冻结测试 `forecast-cost.test.mjs` / `metrics.test.mjs`；
- v1/v2 规格；
- 历史 `m2c_metrics.diff`、`m7_metrics_roundtrip.diff`；
- `messages.jsonl`；
- M4/M6/M8 复核报告；
- PowerContext 服务源码/容器/SQLite 数据库；
- `qoder/`、`gaode/`、`dify/`、`stepfun/` 等其他赛道目录。

## 7. 安全与 Git 边界

- 没有打印、持久化或以命令行参数传递 token；
- 用内存中的真实 token 对仓库做精确扫描，0 hits；
- 没有写入 SSH 私钥或凭据；
- HEAD 仍为 `52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`，分支仍为
  `minimax/sdd-context`；
- tracked/staged diff 为空；没有 Git commit/push/merge/rebase/tag；没有平台提交。

## 8. 剩余风险与 M10 复核建议

1. **P3-M8-3 未完全重写**：M7 的 `test_m7_state_recovery.py` 仍有历史弱自比较
   构造；M9 只修了两个 P2，建议 M10 作为 P3 决定是否继续修。
2. **E2 的外部依赖**：真实服务与凭据是外部环境；本次证据可复核，但不能保证
   评审环境始终有相同服务/token。
3. **Docker/clean-machine 仍缺**：SeekDB 为嵌入式单节点，非集群；没有 Docker
   干净机器复现。
4. **Git 收尾未做**：所有 M9 文件仍未跟踪；M10 复核后需用户授权才能提交。
5. **真实 diff 的 copy 试验**：正向应用在完整实际布局的 copy 中进行，真实
   仓库根只做反向 `--check/--stat`；这是因为真实目标当前已是 after，直接正向
   应用会冲突。该边界已在执行日志明确写出，不应被表述为“在真实仓库根直接
   改写了源码”。

## 9. 最终答复

- 两个 M8 P2：**已修复并有可复现证据**；
- A/B/C/D/E1/E2：**全部通过**（E1 与 E2 分开）；
- 官方六项：**6/6 PASS**；
- 项目状态：**READY FOR M10 FINAL INDEPENDENT REVIEW**；
- 不是“已提交比赛平台”，也不是“最终获奖/验收通过”；等待 M10 复核与用户
  对 Git 收尾的明确授权。