# M3 执行日志

- **日期：** 2026-10-31（Asia/Shanghai）
- **工作树：** `D:\OceanBase-2026\powercontext-minimax`
- **分支 / HEAD：** `minimax/sdd-context` / `52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`
- **M2 基线：** M2 判定 PASS；M3 不重写 M2 核心实现
- **最终 Git 操作：** 无（未 commit / push / merge / rebase / tag）

## 检查点 C0 — 实际状态复核

执行（只读）：

```powershell
git -C D:\OceanBase-2026\powercontext-minimax status --porcelain=v1
git -C D:\OceanBase-2026\powercontext-minimax rev-parse HEAD
git -C D:\OceanBase-2026\powercontext-minimax branch --show-current
```

实际结果：

- 分支 `minimax/sdd-context`，HEAD `52f5f60f…`；
- 所有 `minimax/` 内容为 untracked（`??`），没有 staged 文件；
- 没有把历史状态当成当前状态：M3 重新读取了 M2 报告、证据 JSON、目标代码/测试
  哈希和会话归档。

M2 核心冻结范围（M3 未修改）：

- `context_module/adapters/seekdb/adapter.py`
- `context_module/adapters/powercontext/adapter.py`
- `context_module/ingestion/`、`retrieval/context_builder.py`
- `examples/target_project/src/metrics.mjs`（MiniMax 的成果）
- `examples/target_project/tests/*.mjs`
- `specs/v1|v2/forecast-cost.md`
- M0/M1/M2 历史证据

## 检查点 C1 — M3-A 证据完整性复核

逐项核对官方六项；产物：

- `evidence/M3_OFFICIAL_EVIDENCE_AUDIT.md`
- `evidence/OFFICIAL_ACCEPTANCE_MATRIX.md` 末尾新增 M3-A 复核节

关键核对结果：

| 核对 | 结果 |
|---|---|
| session ID | `mvs_2dca9aea83b6443cb0c3a8d72f2253ab` |
| model / provider / API | `MiniMax-M3.1-Flash` / `minimax` / `anthropic-messages` |
| 原始消息数 | 45 |
| 含工具调用的 assistant 轮次 | 18 |
| toolCall parts | 25（`bash` 15 / `read` 5 / `edit` 3 / `glob` 1 / `write` 1） |
| 改前代码 SHA256 | `23FA4A7E…`（7303 bytes） |
| 改后代码 SHA256 | `cfe12e3a…`（10873 bytes） |
| 目标/回归测试 | `094cc34a…` / `910f6ed7…`，均未变 |
| 红基线 | `tests 10 / pass 4 / fail 6 / exit 1` |
| 绿结果 | `tests 10 / pass 10 / fail 0 / exit 0` |
| 原生 edit | 3 次：目标代码 `src/metrics.mjs` 2 次；临时 `_spec_spotcheck.mjs` 1 次 |

结论：证据链完整；MiniMax 的工作与 DeepSeek 的复核工作分开陈述；红基线标注为
历史事实，不冒充当前可重放结果。

> **M5 计数校准（2026-11-01）：** 上表工具统计由原始 `messages.jsonl` 重新解析：
> 45 条消息、18 个含 `toolCall` 的 assistant 轮次、25 个 toolCall parts；`edit`
> 共 3 次（目标代码 2 次、临时 `_spec_spotcheck.mjs` 1 次），另有 1 次 `write`
> 写同一临时脚本。旧版“18 条 toolCall”把轮次与 parts 混用，且把目标编辑少算成
> 2 次；此处保留原始历史结果，但统计口径已修正。M5 的 `verify_all.py` 新增
> `evidence/minimax-tool-calls` 检查，直接按该口径复算并断言。

## 检查点 C2 — M3-B 一键脚本

新增（只改 `minimax/`）：

- `scripts/demo_cli.py` — `init / context / upgrade / demo / status`
- `scripts/context_server.py` — stdlib HTTP demo
- `scripts/m3_powercontext_roundtrip.py` — 三进程 PC 保存/恢复
- `scripts/verify_all.py` — 35 项检查 + 六项矩阵（含从零复现一致性）
- `scripts/setup.ps1`、`run-demo.ps1`、`verify-all.ps1`、`reset-demo.ps1`
- `requirements.lock`、`pyproject.toml` 依赖更新、`.env.example` 更新

实际运行：

```powershell
.\scripts\setup.ps1 -VenvDir .data\m3setup-venv -DbPath .data\m3setup-db
# SETUP PASS, exit 0
.\scripts\run-demo.ps1 -VenvDir .venv-seekdb -DbPath .data\m3ps-demo -Port 8766
# DEMO PASS, exit 0
.\scripts\run-demo.ps1 -VenvDir .venv-seekdb -DbPath .data\m3ps-demo -Port 8767 -WithPowerContext
# DEMO PASS, exit 0; 3 PC processes
.\scripts\reset-demo.ps1 -Force
# RESET PASS, exit 0; only .data demo targets
```

脚本设计边界：

- SeekDB 使用嵌入式 `pylibseekdb`；没有替换数据库实现；
- PowerContext 使用独立 HTTP 服务；没有迁移到 SeekDB；
- 不自动创建不存在的 PowerContext 服务；
- 不写入真实 token；
- `verify-all.ps1` 无 PC 时返回 PARTIAL（exit 2），有 PC 且要求时返回 PASS（exit 0）。

修复过程中遇到的问题（均记录，不隐藏）：

1. 首次 `setup.ps1` 失败：`requirements.lock` 尚未创建 → 创建固定依赖文件后重跑通过。
2. 当前 shell 是 **Windows PowerShell 5.1**，没有 `pwsh` → 改用
   `C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe` 做子进程复现；
   脚本本身兼容 5.1。
3. `reset-demo.ps1` 初始路径判断写反，会拒绝合法 `.data` 路径 → 改为
   `StartsWith($DataRoot + separator)` 后实测通过。
4. `verify_all.py` 初次对 M2 完成报告使用过窄的字符串判断，误报 FAIL → 改为核对
   `6 PASS / 0 PARTIAL / 0 FAIL / 0 NOT VERIFIED` 和 `Final M2 verdict`。
5. `m2c_test_integrity.json` 的实际结构是 `scan.target/regression`，不是顶层
   `weak_assertions` → 改为遍历 `scan` 中的弱断言计数。

## 检查点 C3 — M3-C README

重写 `README.md`，包含：

1. 背景与目标
2. 架构与边界
3. 职责划分
4. 目录结构
5. 环境要求
6. 依赖版本
7. 初始化
8. 配置
9. 数据导入
10. Context Module 入口
11. 输入/输出结构
12. 完整验证样例
13. v1→v2 操作
14. PowerContext 保存与恢复
15. MiniMax 实际改码过程
16. 测试命令与预期结果
17. 重置
18. 故障排查
19. 已知限制
20. 证据索引
21. 范围声明

状态标记明确区分：**已实测 / 已通过自动测试 / 已完成但未跨机器验证 / 已知限制**。
PowerContext 外部依赖、无 Docker clean-machine、红基线历史性均写明。

## 检查点 C4 — M3-E 从零复现

隔离目录：

```text
D:\OceanBase-2026\powercontext-minimax\minimax\.data\m3-repro\worktree
```

隔离措施：

- 源目录复制时排除 `.data/`、`.venv/`、`.venv-seekdb/`、`__pycache__/`、
  `.pytest_cache/`；
- 新 venv：`.data/venv`；
- 新 SeekDB：`.data/seekdb`；
- 设置 `PIP_NO_CACHE_DIR=1`；
- 使用 Windows PowerShell 5.1 子进程执行。

实际命令与退出码：

| 步骤 | 命令 | 退出码 | 结果 |
|---|---|---:|---|
| 1 | `setup.ps1 -VenvDir .data\venv -DbPath .data\seekdb` | 0 | SETUP PASS；v1 active；3 条证据 |
| 2 | `run-demo.ps1 ... -Port 8781 -WithPowerContext` | 0 | DEMO PASS；v1→v2；HTTP 上下文；PC 三进程 |
| 3 | `verify-all.ps1 ... -RequirePowerContext` | 0 | OVERALL=PASS；34 checks；六项 6/6 |

从零副本中的实际值：

- 新 PC scope：`scp_1fgn1dr4nfa5xn353j3zw1fn9t`
- task-001 artifact：`art_c4fd17840d9f4da59803d959dec3ddcf`
- task-002 artifact：`art_faf339aecf8041c8a7f8a58b14ab9c9d`
- v2 检索距离：`0.487053 / 0.501316 / 0.508576`
- Python：`Ran 13 tests ... OK`
- Node：`10/10`、target `6/6`、regression `4/4`

归档日志：

- `evidence/m3_repro/01-setup-console.txt`
- `evidence/m3_repro/02-run-demo-console.txt`
- `evidence/m3_repro/03-verify-all-console.txt`
- `evidence/m3_repro/m3_setup.json`
- `evidence/m3_repro/m3_demo_run.json`
- `evidence/m3_repro/m3_demo_server.json`
- `evidence/m3_repro/m3_acceptance_result.json`
- `evidence/m3_repro/powercontext/*.json`
- `evidence/m3_repro/04-clean-tree-partial.json`（额外的无 `.data`/无 venv 测试：
  本地 31 checks PASS，PC 未配置 -> 1 项 `NOT VERIFIED`，overall PARTIAL / exit 2）

复制目录 `.data/m3-repro/worktree` 是本地临时目录，**不作为交付证据提交**；它的
只读输出已归档到 `evidence/m3_repro/`。为了确认验证不依赖本地缓存，M3 又从最终
源码树复制出一个**不含 `.data`、不含 venv** 的副本；`verify_all.py` 自行创建
临时 `.data` 后，本地检查全部通过，未配置 PowerContext 时如实返回 PARTIAL/2。
这证明 `verify_all` 不依赖 `.data/m3-repro` 或开发 venv 的缓存（但仍使用同一
台机器上已安装的 Python 依赖）。

## 检查点 C5 — 最终质量门与交付

待最终 `verify-all` 通过后，在此追加最终结果（见下文 C5 最终记录）。当前已完成的
单项结果：

| 检查 | 结果 |
|---|---|
| Python unittest | 13/13 OK |
| Node full | 10/10 pass |
| Node target | 6/6 pass |
| Node regression | 4/4 pass |
| SeekDB v1→v2 | PASS |
| PowerContext 3-process | PASS |
| 静态扫描 | 0 skip / 0 only / 0 todo / 0 弱断言 |
| 格式/编译 | Node syntax OK；Python compileall OK |
| 依赖 | `pip check` OK |
| 官方六项 | 6/6 PASS（本机 + 外部 PC） |

## 检查点 C6 — 清理与范围

- 未删除任何 M0/M1/M2 历史证据；M0 两个报告复制到 `evidence/m0/` 以便提交自包含。
- 未修改 PowerContext 源码、容器或 SQLite 数据库；只创建新 scope/artifact。
- 未修改其他赛道目录。
- 未执行任何 Git 收尾操作；等待用户授权。
- 已清理 `.data/m3-*` 本地演示数据，包括 `.data/m3-repro/worktree` 副本；其
  只读日志已归档到 `evidence/m3_repro/`，交付物不依赖这些本地临时目录。
- 临时 VM 代理（`/dev/shm/pcproxy.py`，PID 494345）在 M3 验证结束后停止并删除；
  这是临时网络转发，不属于项目交付物。未启动/停止/修改 PowerContext 容器。
- `.data/seekdb_m2` 和 `.data/screens` 保留为本地历史痕迹，不进入 Git / 交付；
  历史证据不删除。

## 最终记录（C5）

**最终质量门实际命令：**

```powershell
Set-Location D:\OceanBase-2026\powercontext-minimax\minimax
.\scripts\verify-all.ps1 -VenvDir .venv-seekdb -RequirePowerContext -Output evidence\m3_acceptance_result.json
# VERIFY EXIT=0; OVERALL=PASS EXIT=0; 35 checks; 6/6 matrix PASS
```

完整控制台：`evidence/m3_final_verify_console.txt`。

**最终质量门：** `verify_all.py --require-powercontext` 在最终代码树上运行，
结果以 `evidence/m3_acceptance_result.json` 为准；完整 35 项检查、“六项
6/6 PASS”、exit code `0`（2026-10-31 13:33:53，SHA256 `556B3FCACD1E…`，
经 `scripts/verify-all.ps1` 调用）。完整控制台输出见
`evidence/m3_final_verify_console.txt`（SHA256 `FEC0864F9B4B…`）。
从零隔离副本使用旧版检查脚本，记录为 34 项检查；两者均 PASS。本文件的 C5 表
与 M3 完成报告使用同一结果。

**未覆盖：** Docker clean-machine、第二台机器、PowerContext 自身的安装/重启、
生产并发/鉴权/TLS、语义 embedding 质量。详见 `M3_COMPLETION_REPORT.md` 第 8 节。

> **M5 增补：** M3 的 35 项历史结果保留不动。M5 修复了 `real-diff` 和
> PowerContext 断言，并新增 `evidence/minimax-tool-calls` 检查；有 token 时为
> 36 项，无 token 时本轮实测 33 项（32 PASS + 1 `NOT VERIFIED`，overall
> PARTIAL / exit 2），不能把历史 35/35 冒充成本轮结果。详见
> `M5_EXECUTION_LOG.md`、`M5_TEST_MATRIX.md`。