# M2 执行日志

- 工作树：`D:\OceanBase-2026\powercontext-minimax`
- 分支：`minimax/sdd-context`
- HEAD：`52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`
- 授权范围：只创建/修改本工作树 `minimax/` 下的资产
- 完成时间：2026-10-31（Asia/Shanghai）
- 结论：M2-A / M2-B / M2-C 均完成，未 commit、未 push、未 merge、未 tag、未提交比赛

> 时间来自证据文件；环境准备发生在 12:20 之前，没有单独打点，因此不虚构精确秒数。M2-A 的初次运行和复核运行都列出，二者差异见第 8 节。

## 1. 环境检查

| 检查项 | 实际结果 |
|---|---|
| OS | Windows 11 `10.0.22621-SP0` |
| RAM | 23.8 GB |
| Node | `v24.15.0` |
| Python | `3.12.9`（`C:\Users\谢开然\AppData\Local\Programs\Python\Python312\python.exe`） |
| 本地 Docker | 无 |
| SeekDB/OceanBase 镜像 | Windows 本地无；使用官方 `pylibseekdb` 嵌入式 |
| PowerContext 服务 | VM `192.168.253.128` 上已有 `powercontext:1.4.0`，未启动/停止/修改任何容器 |
| PowerContext 访问 | 经临时本地转发 `127.0.0.1:18000`；只在测试期间使用 |
| 既有服务 | 未启动、停止或重启任何现有容器/服务 |

### 1.1 独立 venv

```powershell
cd D:\OceanBase-2026\powercontext-minimax\minimax
python -m venv .venv-seekdb
.\.venv-seekdb\Scripts\python.exe -m pip install pylibseekdb==1.4.0.post2 PyMySQL==1.2.3
```

实际解释器：`minimax\.venv-seekdb\Scripts\python.exe`；数据库版本验证：

```sql
SELECT VERSION();
-- 5.7.25-OceanBase seekdb-v1.4.0.0
```

`.venv-seekdb/` 与 `.data/` 已加入 `minimax/.gitignore`，不会进入提交。

### 1.2 API 文档核实

在写代码前先读取 PowerContext 的 `/docs`，确认它是内嵌 **OpenAPI 3.0.3**，共 **116 paths**；`/openapi.json`、`/redoc`、`/health` 需要认证。保存为：

- [powercontext_docs.html](powercontext_docs.html)（364,990 bytes）
- [powercontext_openapi.json](powercontext_openapi.json)（609,340 bytes）

实际使用的 API 路径均能在文档中对应，详见 [M2_POWERCONTEXT_EVIDENCE.md](M2_POWERCONTEXT_EVIDENCE.md)。

## 2. M2-A 初次运行（SeekDB）

命令：

```powershell
cd D:\OceanBase-2026\powercontext-minimax\minimax
.\.venv-seekdb\Scripts\python.exe -B scripts\m2a_seekdb_ingest.py --reset
```

记录时间：`2026-10-31T04:20:19Z` → `2026-10-31T04:20:20Z`（本地 12:20:19–12:20:20）。

结果：

- 退出码 `0`
- 空库检查通过
- v1 导入后 `active_version=1`
- v2 导入后 `active_version=2`
- v1 chunk 全部 `is_current=0`；v2 chunk 全部 `is_current=1`
- 更新后检索 `returned_versions=[2]`
- 10 项断言全部 `true`
- 写入 3 条代码/测试 evidence
- SQL log 102 条

关键输出（当时）：

```text
active_version 2
returned_versions [2]
versions [(2, 'active'), (1, 'superseded')]
```

## 3. M2-B（PowerContext 空状态、重启、状态复用）

分三个独立进程执行：

```powershell
.\.venv-seekdb\Scripts\python.exe -B scripts\m2b_powercontext_roundtrip.py init
.\.venv-seekdb\Scripts\python.exe -B scripts\m2b_powercontext_roundtrip.py resume
.\.venv-seekdb\Scripts\python.exe -B scripts\m2b_powercontext_roundtrip.py verify
```

记录时间：`2026-10-31T04:22:52Z` → `04:22:53Z`（本地 12:22:52–12:22:53）。

| 阶段 | PID | 结果 |
|---|---:|---|
| init | 36168 | scope `scp_1bhyqzd28b9hj8ba7tn400ek4a`；空状态 `[]`；artifact `art_6ce6185ed51145bfb44d9150c23a4f83`；退出 0 |
| resume | 31988 | 新进程从 API 读回 `m2-b-task-001`；`context/prepare` ready；写 `m2-b-task-002` artifact `art_f14454c08b984feeb05469900ad7243c`；退出 0 |
| verify | 26724 | 再次新进程读回；两次 prepare 均包含任务；13 项断言 true；退出 0 |

实际问题与修复：

- 旧版 `family: "memory"` 写入被 HTTP 422 拒绝，错误码 `legacy_memory_operation_unsupported`；按文档改用 Atomic Memory（`family: "atomic-memory"` + `schema/kind/text`），201 成功。
- 最初 `second_sequence` 断言写成“必须等于 2”，但 `m2-b-task-002` 是它自己的第一条记录，sequence 本来就是 1；改成 `second_sequence_is_one`，这是修正错误前提，不是放宽验收。

## 4. MiniMax Code 启动与会话建立

### 4.1 启动前配置

- 可执行文件：`D:\MiniMax Code\MiniMax Code.exe`
- 工作区配置：`workingDirectory = "D:\minimax"`；测试时通过文件夹选择器切到 `D:\OceanBase-2026\powercontext-minimax`
- 模式：`coding`
- 模型：`MiniMax-M3.1-Flash` / `M3.1-Flash xhigh`

### 4.2 选择工作区

通过 UI 的文件夹选择器选择 `D:\OceanBase-2026\powercontext-minimax`，确认后进入 coding 模式。截图：

- [screens/m2c-minimax-task-running.png](screens/m2c-minimax-task-running.png)

### 4.3 输入任务

长附件通过剪贴板粘贴时会被 MiniMax 识别为 `pasted-text.txt` 附件（8.5 KB），文本框会清空；因此最终发送方式是：

- 附件：`pasted-text.txt`（完整任务，SHA256 `6febec2a…`）
- 聊天文字：`请执行附件中的完整任务：使用你的原生开发工具实际修改 metrics.mjs，并实际运行 node --test。不要只给建议，不要修改测试。`

会话创建于 `2026-10-31T04:32:29Z`，session ID `mvs_2dca9aea83b6443cb0c3a8d72f2253ab`。

## 5. M2-C 红基线（MiniMax 自己执行）

时间 `12:34:26`。MiniMax 在编辑前运行：

```powershell
cd D:\OceanBase-2026\powercontext-minimax\minimax\examples\target_project
node --test
```

结果：

```text
tests 10
pass 4
fail 6
skipped 0
todo 0
EXITCODE=1
```

失败测试全部是 `forecastCost` 相关；根因是 `metrics.forecastCost is not a function`。原始输出：[m2c_red_baseline_session.txt](m2c_red_baseline_session.txt)。

## 6. M2-C 实际修改（MiniMax 原生 edit）

时间线：

- `12:34:29`：第 1 次 `edit`，抽取 `usableUsage` / `rowCost` / `roundMoney`，重构 `estimateCost`；
- `12:34:34`：第 2 次 `edit`，新增并导出 `forecastCost`；
- 修改只发生在 `minimax/examples/target_project/src/metrics.mjs`。

文件哈希：

```text
before 23FA4A7E007630A597A099827FCF51BED54C8C4395928FC9B4C228AD732584F9
after  CFE12E3A4745165A191BCA54C5DD98DA6F711956A92AC721FB5A3FE8ADAB8C8D
```

MiniMax 的两次目标代码 `edit` toolResult 都是：

```text
Successfully replaced 1 block(s) in ...\src\metrics.mjs
```

完整 diff：[m2c_metrics.diff](m2c_metrics.diff)。

DeepSeek 在此阶段没有对 `src/metrics.mjs` 执行 `edit`/`write`；只读取、哈希、运行测试和整理证据。

## 7. M2-C 绿结果与独立复核

### 7.1 MiniMax 自己跑出的绿

时间 `12:34:36`（最终确认 `12:35:40`）：

```text
tests 10
pass 10
fail 0
skipped 0
todo 0
EXITCODE=0
```

原始输出：[m2c_minimax_test_output.txt](m2c_minimax_test_output.txt)。

### 7.2 DeepSeek 独立复核

```powershell
cd D:\OceanBase-2026\powercontext-minimax\minimax\examples\target_project
node --test
node --test tests/forecast-cost.test.mjs
node --test tests/metrics.test.mjs
```

结果：

- 全量：10/10 pass，exit 0
- 目标：6/6 pass，exit 0
- 回归：4/4 pass，exit 0

Python 侧：

```powershell
cd D:\OceanBase-2026\powercontext-minimax\minimax
python -B -m unittest discover -s tests -t . -v
```

结果：`Ran 13 tests ... OK`，exit 0。

测试完整性扫描：[m2c_test_integrity.json](m2c_test_integrity.json)；`estimateCost` 等价性：[m2c_estimate_equivalence.json](m2c_estimate_equivalence.json)（8/8 相等）。

### 7.3 端到端上下文 bundle

在 M2-C 完成后，从同一组 store 只读重建 [m2c_context_bundle.json](m2c_context_bundle.json)：

- SeekDB：v2 active spec、代码证据（**改前** `23fa4a7e…`）、两个测试证据；
- PowerContext：`m2-b-task-002` 状态；
- `task_state_loaded: true`；
- bundle 边界：`SeekDB=spec/code/test evidence; PowerContext=task state`。

这证明“检索结果 + 任务状态”能够实际组装成下一次任务上下文，而不是只在两个系统里各自留下静态记录。

## 8. 复核中发现并修复的 M2-A 持久化缺陷

### 8.1 现象

初次 M2-A 运行结束时，同一连接内查询 `mm_retrieval_trace` 有两条 trace；但在**新进程**中只读查询时只剩 `m2a-v1-retrieval`，`m2a-v2-retrieval` 丢失。

### 8.2 根因

`SeekDBAdapter.record_trace()` 只执行了 `INSERT`，没有显式 `commit()`。v1 trace 被后续 `begin()` 隐式提交；v2 trace 留在未提交事务里，连接关闭时被回滚。

### 8.3 修复

在 `record_trace()` 的 `ON DUPLICATE KEY UPDATE` 之后加入：

```python
self.connection.commit()
```

并加注释说明“retrieval trace 本身就是证据，不能留在可能被后续 begin()/close() 丢弃的隐式事务里”。

### 8.4 重跑

```powershell
.\.venv-seekdb\Scripts\python.exe -B scripts\m2a_seekdb_ingest.py --reset
```

时间 `04:42:13Z` → `04:42:14Z`（本地 12:42:13–12:42:14），退出 0，10/10 断言仍为 `true`。

复核查询确认两条 trace 在新进程中均可读回：

```text
m2a-v1-retrieval
m2a-v2-retrieval
```

重跑后的代码证据是 **M2-C 修改后**的 `cfe12e3a…`；M2-C 使用的改前快照 `23fa4a7e…` 仍保存在 [m2c_context_bundle.json](m2c_context_bundle.json) 中。这一点在 [M2_SEEKDB_EVIDENCE.md](M2_SEEKDB_EVIDENCE.md) 的“时序说明”和哈希口径说明中明确写出。

## 9. 关键失败与修复汇总

| 问题 | 实际现象 | 处理 |
|---|---|---|
| 旧 memory API 被拒 | HTTP 422 `legacy_memory_operation_unsupported` | 改用官方 Atomic Memory artifact 写入 |
| `adapter.load()` 取错字段 | 读 `payload["artifact_id"]` 时不存在 | 改读 `record["artifact"]["artifact_id"]` |
| M2-B sequence 断言前提错误 | task-002 的第一条 sequence 是 1，不是 2 | 改为 `second_sequence_is_one`，不是放宽 |
| SeekDB trace 丢失 | 新进程只剩 v1 trace | `record_trace()` 显式 commit；重跑 M2-A |
| MiniMax 文件夹选择器 | `Select` 按钮无 InvokePattern | 坐标点击 `(832,550)` 选择目录 |
| 长文本粘贴变附件 | 文本框清空，出现 `pasted-text.txt` chip | 以附件发完整任务 + 短聊天指令 |
| 发送按钮 Disabled | 坐标点击不稳定 | 用 UIA 找到按钮并 `InvokePattern.Invoke()` |
| MiniMax 删除 scratch 文件失败 | Windows 回收站权限/计划错误 | MiniMax 自己找到 `mavis-trash` 并成功清理 |

## 10. 文件与 git 状态

最终只读检查：

```text
HEAD=52f5f60f08cf7eeda54abcb63cd60d0ca14a2816
BRANCH=minimax/sdd-context

git status --porcelain:
?? minimax/.env.example
?? minimax/.gitignore
?? minimax/README.md
?? minimax/context_module/
?? minimax/docs/
?? minimax/evidence/
?? minimax/examples/
?? minimax/pyproject.toml
?? minimax/scripts/
?? minimax/specs/
?? minimax/tests/

git diff --cached --name-status:
(empty)
```

- 所有新增/修改资产都在 `minimax/` 下。
- `qoder/`、`gaode/`、`dify/`、`stepfun/`、PowerContext 源码没有改动。
- 没有 `git add`、`commit`、`push`、`merge`、`tag`；没有提交比赛。

## 11. 当前阶段结论

- M2-A：**PASS**
- M2-B：**PASS**
- M2-C：**PASS**
- 统一验收：见 [M2_COMPLETION_REPORT.md](M2_COMPLETION_REPORT.md)
- 下一步：停止，等待 M3 授权。

## 12. 收尾与最终状态

M2 证据完成后做了以下收尾，不影响已记录的证据：

- 停止并删除临时 PowerContext 转发代理
  `/dev/shm/pcproxy.py`（PID 382700），确认 `18001` 不再监听；
- 删除本地临时 smoke 数据库目录：
  `.data/seekdb_adapter_smoke`、`.data/seekdb_smoke`、
  `.data/seekdb_smoke2`、`.data/seekdb_tx`；
- 保留 `.data/seekdb_m2`（M2-A 实际数据库）和 `.data/screens`（截图副本）；
- 未启动/停止/重启任何既有 PowerContext 或 Docker 服务。

最终只读检查：

```text
HEAD=52f5f60f08cf7eeda54abcb63cd60d0ca14a2816
BRANCH=minimax/sdd-context

node --test                        exit 0, 10/10 pass
node --test tests/forecast-cost    exit 0, 6/6 pass
node --test tests/metrics           exit 0, 4/4 pass
python -m unittest discover         exit 0, Ran 13 tests, OK

git status --porcelain             只有 minimax/ 未跟踪资产
git diff --cached --name-status    empty
```

- 目标代码 `metrics.mjs`：`cfe12e3a…`（M2-C 修改后）
- 两个测试文件：`094cc34a…`、`910f6ed7…`（未变）
- 规格 v1/v2：`1f9e2fe2…`、`25aed103…`（未变）
- `m2c_context_bundle.json` 的代码证据仍是 M2-C 前快照 `23fa4a7e…`

M2 已完成，停止，等待 M3 授权。