# M3-A — 官方六项证据完整性复核

- **复核日期：** 2026-10-31（Asia/Shanghai）
- **复核对象：** `minimax/` 下 M2 证据、当前代码、当前测试
- **复核方式：** 只读文件检查 + 重新执行当前可执行命令；未修改 M2 核心实现、测试、规格或历史证据
- **结论：** 6/6 项均有源码、证据文件、实际命令、结果和复现说明；其中红基线属历史证据，不能在不回退代码的情况下重放

> 本复核区分三种事实：
> 1. **历史事实**：MiniMax 会话中实际发生过、已归档的原始输出；
> 2. **当前事实**：本次复核重新执行当前代码得到的结果；
> 3. **边界事实**：外部服务、干净机器等未由本项目控制的事项。
>
> 不把 DeepSeek 的工作写成 MiniMax 的工作；不把历史红基线写成当前可重放结果。

## 1. 六项逐项复核

| # | 官方项 | 源码 / 实现 | 证据文件 | 实际命令 | 结果 | 复现说明 |
|---:|---|---|---|---|---|---|
| 1 | 能够运行 | `scripts/setup.ps1`、`scripts/demo_cli.py`、`scripts/context_server.py`、`context_module/` | `evidence/m3_repro/01-setup-console.txt`、`m3_repro/m3_setup.json`、`m3_repro/m3_demo_run.json`、`m3_repro/03-verify-all-console.txt`、`m3_repro/04-clean-tree-partial.json` | `.\scripts\setup.ps1`；`.\scripts\run-demo.ps1`；`.\scripts\verify-all.ps1 -RequirePowerContext`；无 `.data`/无 venv 源码副本 `verify_all.py` | **PASS**：隔离副本中新 venv、新 SeekDB、v1→v2、HTTP 上下文、PC 往返均成功，`verify-all` 34 项检查全 PASS，exit 0；另在无 `.data` 副本中本地 31 checks PASS，未配置 PC 时诚实返回 PARTIAL/2 | 需 Python 3.12、Node ≥20、可访问 PyPI；PowerContext 需外部服务；无 Docker 干净机器测试 |
| 2 | MiniMax 实际参与 | `examples/target_project/src/metrics.mjs` 的 `forecastCost`；会话中的原生 `read`/`edit`/`bash` | `evidence/minimax_session/{manifest.json,messages.jsonl,m2c_session_summary.json,m2c_prompt.txt}`、`M2_MINIMAX_CODE_SESSION.md`、`m2c_metrics.diff`、`m2c_red_baseline_session.txt`、`m2c_minimax_test_output.txt`、`m2c_test_integrity.json` | `python -B scripts\verify_all.py --require-powercontext`（session/model/messages/tool-calls/diff/red/green 检查）+ `Get-Content evidence\minimax_session\messages.jsonl`；核对 SHA256；`node --test` | **PASS**：session `mvs_2dca9aea83b6443cb0c3a8d72f2253ab`；模型 `MiniMax-M3.1-Flash`；provider `minimax`；45 条消息；18 个含 toolCall 的 assistant 轮次 / 25 个 toolCall parts；原生 `edit` 3 次（目标代码 2 次、临时脚本 1 次）；目标代码仅 `metrics.mjs` 变化 | 会话本身不可由脚本重放；证据可静态复核；当前代码测试可重放 |
| 3 | 上下文正确 | `context_module/retrieval/context_builder.py`、`context_module/ingestion/service.py`、`scripts/demo_cli.py` | `m3_demo_run.json`、`m3_repro/m3_demo_run.json`、`m2c_context_bundle.json`、`M2_SEEKDB_EVIDENCE.md` | `python scripts\demo_cli.py demo`；`python scripts\demo_cli.py context --spec-version 1|2`；`POST /api/context` | **PASS**：v1 上下文 `spec_version=1`；v2 上下文 `spec_version=2`；均含 code/test；v2 后 v1 `superseded` | 新 DB 可重放；上下文内容中 spec 摘录来自真实 v1/v2 文件 |
| 4 | 数据库实际参与 | `context_module/adapters/seekdb/adapter.py`、embedded `pylibseekdb` | `m2a_seekdb_run.json`、`m2a_sql_log.txt`、`M2_SEEKDB_EVIDENCE.md`、`m3_repro/m3_demo_run.json` | `python scripts\demo_cli.py init`；`upgrade`；SQL `SELECT VERSION()`、`COSINE_DISTANCE(...)` | **PASS**：`5.7.25-OceanBase seekdb-v1.4.0.0`；真实距离 `0.487053 / 0.501316 / 0.508576`；v2 查询只返回 v2；trace 持久化 | 嵌入式单节点；不是独立数据库服务；新数据目录可重放 |
| 5 | 状态能够复用 | `context_module/adapters/powercontext/adapter.py`、`scripts/m3_powercontext_roundtrip.py` | `m2b_init.json`、`m2b_resume.json`、`m2b_verify.json`、`M2_POWERCONTEXT_EVIDENCE.md`、`m3_repro/powercontext/*.json` | 三个独立进程：`m3_powercontext_roundtrip.py init/resume/verify` | **PASS（M3 新证据）**：新 scope `scp_245h3ynqgtc8cv5przp3pt7rnm`；artifact `art_87e618efa5bc45a39fdf516a62bf133f` → `art_aede4750425f4b088c2ebe817cbf9438`；8/8 断言（M3 旧脚本；M5 已改为 12 项结构化比较，未重跑） | **外部依赖**：PowerContext 1.4.0 服务须已运行；脚本不启动/迁移它；本机无 Docker，服务在 VM |
| 6 | 代码修改有效 | `metrics.mjs`（MiniMax 改） + 未修改的 6 个目标测试 / 4 个回归测试 | `m2c_red_baseline_session.txt`、`m2c_minimax_test_output.txt`、`m2c_metrics.diff`、`m2c_test_integrity.json` | `node --test`；`node --test tests/forecast-cost.test.mjs`；`node --test tests/metrics.test.mjs` | **PASS**：历史红 `10 tests / pass 4 / fail 6 / exit 1`；当前绿 `pass 10 / fail 0 / exit 0`；target 6/6；regression 4/4 | 当前绿结果可重放；红基线为历史证据，M3 不回退代码重放 |

## 2. MiniMax 会话交叉核对

| 项目 | 实际值 | 证据 |
|---|---|---|
| Session ID | `mvs_2dca9aea83b6443cb0c3a8d72f2253ab` | `minimax_session/manifest.json` |
| Model / provider / API | `MiniMax-M3.1-Flash` / `minimax` / `anthropic-messages` | `m2c_session_summary.json`; `messages.jsonl` |
| 消息数 | 45 | `messages.jsonl` |
| 用户任务入口 | `m2c_chat_message.txt`（165 bytes） | `minimax_session/` |
| Prompt / attachment | `8681 bytes`，SHA256 `6febec2ab29c5f19991ed456888cbde184a8bb6fe18399f6bfa8d3e029a5c09b` | `m2c_prompt.txt`、`m2c_attachment.txt` |
| 会话侧规范化 prompt hash | `bf7be26021c63749cbe316d2ad3fd0f07ba634ffd4ef13495b107ea8db8203e5` | `m2c_session_summary.json` |
| 改前代码 | `23FA4A7E007630A597A099827FCF51BED54C8C4395928FC9B4C228AD732584F9`（7303 bytes） | `m2c_test_integrity.json`、diff 基线 |
| 改后代码 | `cfe12e3a4745165a191bca54c5dd98da6f711956a92ac721fb5a3fe8adab8c8d`（10873 bytes，279 行） | 当前文件、`m2c_test_integrity.json` |
| 目标测试 / 回归测试 | `094cc34a…` / `910f6ed7…`（均未变） | `m2c_test_integrity.json` |
| 原生 edit | 3 次：目标代码 2 次、临时 `_spec_spotcheck.mjs` 1 次；结果均为 `Successfully replaced 1 block(s)` | `messages.jsonl` |
| toolCall 统计 | 18 个含工具调用的 assistant 轮次 / 25 个 toolCall parts（`bash` 15、`read` 5、`edit` 3、`glob` 1、`write` 1） | `messages.jsonl` 逐行重算 |
| 红基线 | `tests 10 / pass 4 / fail 6 / exit 1` | `m2c_red_baseline_session.txt` |
| 绿结果 | `tests 10 / pass 10 / fail 0 / exit 0` | `m2c_minimax_test_output.txt`、`tests/m2c-final-node-test.txt` |

**归属结论：** `metrics.mjs` 的两处目标代码编辑出现在 MiniMax 会话的 assistant `edit` toolCall 及其 toolResult 中；第 3 次 `edit` 和 1 次 `write` 只操作被删除的临时脚本 `_spec_spotcheck.mjs`。DeepSeek 侧仅进行只读检查、哈希、测试和文档整理。没有证据支持“DeepSeek 代改后写成 MiniMax 的工作”。

## 3. 本次复核实际重跑的命令与结果

| 命令 | 结果 |
|---|---|
| `python -m unittest discover -s tests -t . -v` | `Ran 13 tests ... OK`，exit 0 |
| `node --test`（target project） | `pass 10 / fail 0`，exit 0 |
| `node --test tests/forecast-cost.test.mjs` | `pass 6 / fail 0`，exit 0 |
| `node --test tests/metrics.test.mjs` | `pass 4 / fail 0`，exit 0 |
| `python scripts/verify_all.py --require-powercontext` | 最终树 35 checks PASS，matrix 6/6 PASS，exit 0（隔离副本 34 checks；M5 新增 tool-call 检查后为 36 项） |
| isolated repro `setup.ps1` | SETUP PASS，exit 0 |
| isolated repro `run-demo.ps1 -WithPowerContext` | DEMO PASS，exit 0 |
| isolated repro `verify-all.ps1 -RequirePowerContext` | OVERALL=PASS，exit 0 |

完整输出见 `evidence/m3_repro/`。

### 3.1 可复制命令（本次实际执行）

```powershell
# 0) 当前树（M3 最终质量门）
cd D:\OceanBase-2026\powercontext-minimax\minimax
.\scripts\verify-all.ps1 -VenvDir .venv-seekdb -RequirePowerContext

# 1) 运行 / 初始化（隔离副本使用新 venv + 新 DB）
.\scripts\setup.ps1 -VenvDir .data\venv -DbPath .data\seekdb
.\scripts\run-demo.ps1 -VenvDir .data\venv -DbPath .data\seekdb -Port 8781 -WithPowerContext
.\scripts\verify-all.ps1 -VenvDir .data\venv -RequirePowerContext

# 2) MiniMax 证据核对（session/model/messages/diff/red/green 哈希）
python -B scripts\verify_all.py --require-powercontext

# 3) 上下文正确（v1/v2；输出在 JSON 的 spec_version/specs/code/tests）
python -B scripts\demo_cli.py demo --db .data\seekdb_m3 --json-out evidence\m3_demo_run.json

# 4) SeekDB 实际查询（真实 COSINE_DISTANCE + trace）
python -B scripts\demo_cli.py upgrade --db .data\seekdb_m3

# 5) PowerContext 三进程（需外部服务，token 从环境读取）
python -B scripts\m3_powercontext_roundtrip.py init
python -B scripts\m3_powercontext_roundtrip.py resume
python -B scripts\m3_powercontext_roundtrip.py verify

# 6) 代码修改有效（target/regression/full）
cd examples\target_project
node --test tests\forecast-cost.test.mjs
node --test tests\metrics.test.mjs
node --test
```

> 表中第 2 项（MiniMax）的“实际命令”是 `verify_all.py` 的
> `evidence/minimax-*`、`evidence/real-diff`、`evidence/red-baseline`、
> `evidence/green-result` 检查；不是凭报告文字判定。PowerContext 命令需要
> `POWERCONTEXT_BASE_URL` 和 `POWERCONTEXT_ACCESS_TOKEN`（后者不在仓库中）。

## 4. 未验证 / 不能夸大的部分

- **红基线不是当前可重放结果**：当前 `metrics.mjs` 已实现，直接运行只会得到绿色；红基线是 MiniMax 会话中改前实际输出。
- **MiniMax 会话不可自动重放**：归档证据可核验，但不能保证未来用同一模型得到逐字相同的编辑。
- **PowerContext 是外部服务**：M3 脚本不启动它；本次在既有 VM 服务上创建了新 scope，未重启/迁移/修改该服务。
- **没有 Docker 干净机器测试**：M3-E 是独立目录 + 新 venv + 新 SeekDB 的本地干净副本，不是 Docker clean-machine。
- **SeekDB 是嵌入式单节点**：没有多节点、高可用或生产运维验证。
- **embedding 是确定性特征哈希**，不是语义 embedding 模型；检索质量只证明工程链路，不证明语义最优。