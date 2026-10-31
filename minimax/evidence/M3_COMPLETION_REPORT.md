# M3 完成报告

- **阶段：** M3 — 最终交付加固（脚本、证据、复现、文档）
- **日期：** 2026-10-31
- **工作树：** `D:\OceanBase-2026\powercontext-minimax`
- **分支 / HEAD：** `minimax/sdd-context` / `52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`
- **最终判定：** **PASS（交付加固范围）/ 有明确外部依赖与未跨机器验证边界**
- **正式六项：** **6 PASS / 0 PARTIAL / 0 FAIL / 0 NOT VERIFIED**

> 本报告只评价 M3 交付加固范围。M2 核心实现未重写；M2 的 PASS 结论继续有效。
> 红基线是历史证据，不能在不回退 `metrics.mjs` 的情况下重放；本报告不把它写成
> 当前可一键重放。

## 1. M3 完成内容

| 工作项 | 产物 | 结果 |
|---|---|---|
| M3-A 官方六项证据完整性复核 | `M3_OFFICIAL_EVIDENCE_AUDIT.md`、`OFFICIAL_ACCEPTANCE_MATRIX.md` 追加节 | 6/6 项有源码、证据、命令、结果、复现说明 |
| M3-B 一键脚本 | `setup.ps1` / `run-demo.ps1` / `verify-all.ps1` / `reset-demo.ps1` + Python helpers | 已实测；幂等；显式 exit code |
| M3-C README | `README.md` | 19 节齐全；四类状态标记；PowerContext 外部依赖写明 |
| M3-D 统一证据索引 | `FINAL_EVIDENCE_INDEX.md` | 覆盖 M0/M1/M2/M3；历史证据保留；重复/过期引用已说明 |
| M3-E 从零复现 | `evidence/m3_repro/` | 新 venv、新 SeekDB、隔离副本；34 checks PASS；完整日志（最终树另跑 35 checks） |

## 2. 官方六项（M3 判定）

| # | 官方项 | M3 判定 | 关键证据 |
|---:|---|---|---|
| 1 | 能够运行：干净环境可以初始化、启动并执行验证样例 | **PASS** | 隔离副本 `setup`、`run-demo`、`verify-all` 均 exit 0；新 venv + 新 SeekDB |
| 2 | MiniMax 实际参与：有本次任务、上下文和实际代码修改记录 | **PASS** | session `mvs_2dca…`；`MiniMax-M3.1-Flash`；45 条消息；18 个含工具调用的轮次 / 25 个 toolCall parts；原生 `edit` 3 次（目标代码 2、临时脚本 1）；真实 diff |
| 3 | 上下文正确：有效规格、代码、测试；v2 后使用更新内容 | **PASS** | v1 active=1 → v2 active=2；v1 superseded；v2-only 检索；上下文含 v2/code/tests |
| 4 | 数据库实际参与：SeekDB 真正存储并查询工程资料 | **PASS** | `seekdb-v1.4.0.0`；真实距离 `0.487053/0.501316/0.508576`；trace 持久化 |
| 5 | 状态能够复用：保存 → 重启/新进程 → 读取 → 下一任务使用 | **PASS** | M3 新 scope `scp_245h…`；task-001 → task-002；8/8 断言（M3 旧脚本；M5 严格 12 项未重跑）；从零副本另一新 scope |
| 6 | 代码修改有效：改前红、改后绿、回归测试通过 | **PASS** | 历史红 `6 fail/exit 1`；当前 `10/10`、target `6/6`、regression `4/4`、exit 0；测试哈希不变 |

详细证据：`M3_OFFICIAL_EVIDENCE_AUDIT.md`、`OFFICIAL_ACCEPTANCE_MATRIX.md`、
`m3_repro/m3_acceptance_result.json`。

## 3. 八个必答问题

### Q1. 评委能否独立完成初始化？

**能（已实测）。** 在隔离副本中用新 venv 和新 SeekDB 数据目录执行：

```powershell
.\scripts\setup.ps1 -VenvDir .data\venv -DbPath .data\seekdb
```

结果 `SETUP PASS`、exit 0；v1 active，3 条工程证据。前提是机器有 Python 3.12、
Node ≥20，且首次能从 PyPI 安装固定依赖。没有 Docker 也能做，因为 SeekDB 是嵌入式。

**边界：** 没有在 Docker/第二台机器上验证，不能承诺“任意干净机器无条件成功”。
本次实际命令使用 `-VenvDir .data\venv`（隔离副本）或 `.venv-seekdb`（开发环境）；
默认 `.venv` 只是同一参数的不同取值，未在干净机器上单独用默认名重跑。

### Q2. 评委能否跑完整验证样例？

**能（本地部分已实测）。** `run-demo.ps1` 完成：

```text
init v1 → 组装 v1 上下文 → 导入 v2（v1 superseded）
→ 组装 v2 上下文 → 启动 HTTP Context Module
→ /api/health + /api/context 验证 spec=2/code/tests
```

PowerContext 部分需要外部服务；`-WithPowerContext` 在有服务时执行三进程保存/恢复。
没有服务时脚本明确显示 `NOT VERIFIED`，`verify-all.ps1` 返回 PARTIAL（exit 2），
不伪造 PASS。

### Q3. MiniMax 实际参与的证据是否完整？

**完整。** 不是只看一句自述，而是同时具备：

- 原始 session `mvs_2dca9aea83b6443cb0c3a8d72f2253ab`；
- `MiniMax-M3.1-Flash` / provider `minimax` / API `anthropic-messages`；
- 45 条 `messages.jsonl`（18 个含 toolCall 的 assistant 轮次 / 25 个 toolCall parts）；
- 原生 `read` / `edit` / `bash` 轨迹；
- `edit` 共 3 次：目标代码 `src/metrics.mjs` 2 次、临时 `_spec_spotcheck.mjs` 1 次；另有 1 次 `write` 写同一临时脚本；
- 改前/改后 SHA256 和真实 diff；
- 改前红基线、改后绿结果，均来自 MiniMax 会话的 `bash` toolResult；
- 测试文件哈希未变。

**边界：** 会话不可自动重放；证据是历史归档，可只读核验，不应写成“DeepSeek 代改”。

### Q4. SeekDB 是否真正参与了任务上下文？

**是（已实测）。** 当前树重建了真实嵌入式 SeekDB：

- `SELECT VERSION()` = `5.7.25-OceanBase seekdb-v1.4.0.0`；
- `VECTOR(1024)` + HNSW/cosine + FULLTEXT，真实 `COSINE_DISTANCE` 返回距离；
- v2 查询只返回 v2 chunk；
- v2 上下文 `spec_version=2`，并含真实代码/测试引用；
- 检索 trace 写入 `mm_retrieval_trace`，可由新进程读取。

**边界：** 嵌入式单节点；不证明集群/生产运维；embedding 是确定性特征哈希，不是
语义模型。

### Q5. PowerContext 是否真正复用了状态？

**是（M3 新证据，已实测）。** 三个独立进程：

```text
PID 13272  init   → scope scp_245h3ynqgtc8cv5przp3pt7rnm; task-001 art_87e618…
PID 17800  resume → 新进程加载 prior; prepare; task-002 art_aede475…
PID 36920  verify → 第三进程加载 task-002; GET artifact; 8/8 断言 true
```

从零副本又创建了另一个新 scope `scp_1fgn…`，同样 8/8 断言。

**边界：** PowerContext 是外部服务，M3 没有启动/重启/迁移它；没有运行中的服务时
只能 `NOT VERIFIED`。该服务使用独立 SQLite 后端，未被迁移到 SeekDB。

### Q6. 红→绿是否完全可复现？

**绿：完全可复现（已实测）。**

```powershell
node --test tests\forecast-cost.test.mjs   # 6/6
node --test tests\metrics.test.mjs         # 4/4
node --test                                # 10/10
```

**红：不是当前可一键重放，原因已公开。** 当前 `metrics.mjs` 已由 MiniMax 实现
`forecastCost`；直接运行只会是绿色。红基线来自改前会话
（`m2c_red_baseline_session.txt`：`pass 4 / fail 6 / exit 1`），M3 没有为了演示
回退 MiniMax 的核心成果，也没有修改测试/断言来“制造”红或绿。

因此准确表述是：**红→绿链路的历史证据完整，当前绿结果可重放；完整红基线需要
回退 `metrics.mjs` 到 `23FA4A7E…` 才能重放，M3 不执行该回退。**

### Q7. 还有哪些环境依赖？

| 依赖 | 是否必需 | 说明 |
|---|---|---|
| Python 3.12 | 是 | 新 venv；`pylibseekdb==1.4.0.post2` 的平台 wheel |
| Node.js ≥20 | 是 | 目标/回归测试；实测 v24.15.0 |
| PyPI / 网络 | 首次安装 | 依赖固定；装完后本地运行不需要网络 |
| Windows PowerShell 5.1+ | 是（一键脚本） | 已在 5.1 实测；Linux 可按 README 手工执行 Python 命令 |
| PowerContext 1.4.0 服务 | 仅第 5 项 | 外部 HTTP 服务；不随项目启动；需 token |
| Docker | 否 | 未使用；没有 Docker clean-machine 验证 |
| 第二台机器 | 否 | 未做跨机器验证，属于已知限制 |

### Q8. 是否已经可以交付/提交？

**可以进入用户复核和提交准备，但不能说“无条件生产可复现”。**

- 本机/隔离副本的完整验证为 **PASS**（最终树 35 checks，隔离副本 34 checks；六项均 6/6，exit 0；M5 新增 tool-call 检查后为 36 项）；
- 交付物、README、证据索引、从零日志齐全；
- 外部 PowerContext 依赖、无 Docker clean-machine、红基线历史性均已写明；
- **尚未执行 Git 收尾**（commit/push/merge/tag）或平台提交，等待用户明确授权；
- 建议评委按 README 第 7/12/14 节操作；若没有 PowerContext，接受第 5 项为
  `NOT VERIFIED`，其余五项仍可独立验证。

## 4. 质量门结果

| 检查 | 结果 |
|---|---|
| Python unittest | `Ran 13 tests ... OK`，exit 0 |
| Node full | `10 pass / 0 fail`，exit 0 |
| Node target | `6 pass / 0 fail`，exit 0 |
| Node regression | `4 pass / 0 fail`，exit 0 |
| SeekDB v1→v2 | 真实 DB，PASS |
| PowerContext 3-process | 8/8 断言，PASS（M3 历史脚本；M5 已改为严格 12 项断言，未重跑） |
| 静态扫描 | 0 skip / 0 only / 0 todo / 0 弱断言 |
| 格式 / 语法 | Node syntax OK；Python compileall OK；UTF-8 |
| 依赖 | `pip check` 无 broken requirements |
| 官方六项 | 6/6 PASS |
| 最终 `verify_all.py` | 最终树 35 checks PASS；overall PASS；exit 0（隔离副本 34 checks；M5 新增 tool-call 检查后为 36 项） |

最终结果文件：`evidence/m3_acceptance_result.json`（根目录最终运行）和
`evidence/m3_repro/m3_acceptance_result.json`（从零副本）；最终一键执行的控制台
原文在 `evidence/m3_final_verify_console.txt`（35 个 `[PASS]`，0 个 `[FAIL]`）。

> 最终质量门的具体运行时间、命令和输出尾部见
> `M3_EXECUTION_LOG.md` 的 C5 记录；本报告不重复粘贴 34 条 stdout。

## 5. M3 改动清单

新增/修改（全部位于 `minimax/`）：

- `README.md`（19 节重写）
- `requirements.lock`（固定依赖）
- `pyproject.toml`（依赖与 README 一致）
- `.env.example`（M3 配置；删除过期占位）
- `.gitignore`（新增 `.venv/`）
- `tests/acceptance/README.md`（红基线改为历史说明）
- `scripts/demo_cli.py`
- `scripts/context_server.py`
- `scripts/m3_powercontext_roundtrip.py`
- `scripts/verify_all.py`
- `scripts/setup.ps1`
- `scripts/run-demo.ps1`
- `scripts/verify-all.ps1`
- `scripts/reset-demo.ps1`
- `evidence/M3_OFFICIAL_EVIDENCE_AUDIT.md`
- `evidence/M3_EXECUTION_LOG.md`
- `evidence/M3_COMPLETION_REPORT.md`
- `evidence/FINAL_EVIDENCE_INDEX.md`
- `evidence/m0/`（M0 报告副本）
- `evidence/m3_*`、`evidence/m3_powercontext/`、`evidence/m3_repro/`（实际运行证据）

**未修改：** SeekDB 核心检索逻辑、规格版本管理、PowerContext 状态持久化、
MiniMax 的 `metrics.mjs` 成果、6 个目标测试、4 个回归测试、规格正文、M2 历史
证据、其他赛道目录、PowerContext 源码/容器/SQLite 数据库。

## 6. 六项矩阵最终状态

| Result | Count |
|---|---:|
| PASS | **6** |
| PARTIAL | 0 |
| FAIL | 0 |
| NOT VERIFIED | 0 |

矩阵逐项证据与边界见 `OFFICIAL_ACCEPTANCE_MATRIX.md` 和
`M3_OFFICIAL_EVIDENCE_AUDIT.md`。`RED BASELINE` 是测试证据，不是正式状态。

## 7. 已知限制（不隐藏）

1. 没有 Docker/干净虚拟机/第二台机器复现；只有独立目录 + 新 venv + 新 SeekDB。
2. PowerContext 是外部服务；本项目不安装、不启动、不迁移它。
3. SeekDB 是嵌入式单节点；没有集群/高可用/并发压测。
4. Embedding 是确定性特征哈希；检索质量只证明工程链路。
5. 红基线是历史证据；当前代码只产生绿色。
6. MiniMax 会话不可自动重放；归档证据可静态核验。
7. HTTP server 是 demo（stdlib、无生产鉴权/TLS/限流）。
8. 一键 `.ps1` 以 Windows 为主；Linux 需手工执行 Python 命令。
9. 未执行 Git commit/push/merge/tag，也未提交平台。

## 8. 最终结论

**M3 交付加固：PASS。**

评委可以按 README 从零完成初始化、v1→v2、上下文组装、目标/回归测试和一键验证；
有 PowerContext 时可完成跨进程状态复用验证。所有未覆盖事项均在第 7 节和 README
第 19 节明确标注，没有用 skip、删断言、改预期或伪造外部服务来获得 PASS。

**下一步：** 停止写操作，等待用户授权后再做 Git 收尾/提交；本报告不代替用户的
最终提交决定。