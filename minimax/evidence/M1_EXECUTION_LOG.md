# M1 执行日志

- 记录时间：2026-10-31（Asia/Shanghai）
- 阶段：M1（接入准备 / 骨架 / 真实样例 / 规格 / 接口 / 基线）
- 分支：`minimax/sdd-context`
- Worktree：`D:\OceanBase-2026\powercontext-minimax`
- 锁定基线：`52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`
- 执行者：DeepSeek Harness（M1 脚手架与审计）；MiniMax Code 尚未参与代码修改

> 本日志只记录 M1 实际做过的操作。M1 **没有**启动 seekdb、PowerContext、
> Docker、Ollama、Dify、Harbor，也没有调用模型 API，没有提交、推送、合并、
> 打 Tag 或提交测评。所有新增文件仍在 `minimax/` 下，未 stage。

## 0. 环境检查

| 项目 | 结果 |
|---|---|
| Windows | 23.8 GB RAM；C: 52.9 GB / D: 48.3 GB |
| Python | 3.12.9（首选）；3.13.3 也可用于语法检查 |
| Node.js | v24.15.0，内置 test runner |
| Git | 多 worktree 单仓；common git dir 为 `D:/OceanBase-2026/powercontext/.git` |
| Docker CLI | Windows 主机无 Docker；VM 有 Docker 29.7.2 + Compose v5.5.0 |
| seekdb | `pylibseekdb` 未安装；M1 未安装、未启动 |
| PowerContext | VM 上 `powercontext:1.4.0` SQLite healthy；M1 未改、未迁移 |
| MiniMax Code | 已安装/已配置；worker 有 read/write/edit/bash 等工具；无 CLI；M1 未启动应用、未调用模型 |

## 1. 阶段 A：Worktree 预检与创建

### A1. 基线预检

```powershell
git -C D:\OceanBase-2026\powercontext rev-parse --verify origin/2026-competition-ecosystem
git -C D:\OceanBase-2026\powercontext rev-parse --verify 52f5f60f
git -C D:\OceanBase-2026\powercontext worktree list
```

结果：

- `origin/2026-competition-ecosystem` = `52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`。
- 本地 `2026-competition-ecosystem` 旧指针为 `d647275c`，落后 origin 3 个提交；
  这 3 个提交只改 `qoder/`，未触碰。
- 已存在 15 个其他 worktree；M1 未进入、未修改、未删除。

### A2. 创建 worktree

```powershell
git -C D:\OceanBase-2026\powercontext worktree add `
  -b minimax/sdd-context `
  D:\OceanBase-2026\powercontext-minimax `
  52f5f60f
```

退出码：`0`。

说明：PowerShell 将 git 的 stderr 进度输出包装成 `NativeCommandError`，但 git
实际成功；随后复核 HEAD、branch、status、git-dir，未使用 `--force`，未覆盖
任何已有分支或 worktree。

### A3. 创建后复核

```powershell
git -C D:\OceanBase-2026\powercontext-minimax rev-parse HEAD
git -C D:\OceanBase-2026\powercontext-minimax branch --show-current
git -C D:\OceanBase-2026\powercontext-minimax status --short
git -C D:\OceanBase-2026\powercontext-minimax rev-parse --git-dir
```

结果：

- HEAD = `52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`（与锁定 SHA 一致）。
- branch = `minimax/sdd-context`。
- 初始 status 干净。
- git-dir = `D:/OceanBase-2026/powercontext/.git/worktrees/powercontext-minimax`。

## 2. 阶段 B：`minimax/` 骨架

在 `D:\OceanBase-2026\powercontext-minimax\minimax` 下创建：

```text
context_module/{core,ingestion,retrieval,adapters/{seekdb,powercontext},api}
specs/{v1,v2}
examples/target_project/{src,tests}
tests/{unit,integration,acceptance}
scripts
evidence
```

所有创建/修改都在新 worktree 的 `minimax/` 下；`qoder/`、`gaode/`、`dify/`、
`stepfun/` 和 PowerContext 源码未改。

## 3. 阶段 C：真实样例与红绿基线

### C1. 源文件与哈希

```powershell
Get-FileHash -Algorithm SHA256 D:\AI-Fitness\scripts\agent-eval\metrics.mjs
Get-FileHash -Algorithm SHA256 `
  D:\OceanBase-2026\powercontext-minimax\minimax\examples\target_project\src\metrics.mjs
```

结果：

```text
source       23FA4A7E007630A597A099827FCF51BED54C8C4395928FC9B4C228AD732584F9
destination  23FA4A7E007630A597A099827FCF51BED54C8C4395928FC9B4C228AD732584F9
source_bytes=7303  destination_bytes=7303
```

`src/metrics.mjs` 是逐字节复制，未改。来源记录在
`examples/target_project/PROVENANCE.md`。

### C2. 保留的既有测试

```powershell
cd D:\OceanBase-2026\powercontext-minimax\minimax\examples\target_project
node --test tests/metrics.test.mjs
```

结果：`tests 4 / pass 4 / fail 0`，退出码 `0`。

证据：`evidence/tests/preserved-metrics-baseline.txt`。

### C3. 目标测试（修改前必须失败）

```powershell
node --test tests/forecast-cost.test.mjs
```

结果：`tests 6 / pass 0 / fail 6`，退出码 `1`。

失败原因：

- `forecastCost must be implemented to unlock the target tests`，实际类型
  `undefined`，期望 `function`；
- 其余 5 项为 `TypeError: metrics.forecastCost is not a function`。

这不是依赖缺失、运行时缺失、skip 或环境错误。证据：
`evidence/tests/target-forecast-red.txt`。

### C4. 合并基线

第一次尝试：

```powershell
node --test tests
```

退出码：`1`。但失败原因是 Node v24 把目录参数当成模块路径：
`Cannot find module ...\tests`，**不是**目标功能的红基线，不能作为证据。

修正为：

```powershell
node --test
```

结果：`tests 10 / pass 4 / fail 6`，退出码 `1`。证据：
`evidence/tests/combined-red-baseline.txt`。

所有文档和 `package.json` 已统一改为 `node --test`；不再使用
`node --test tests`。

## 4. 阶段 D：规格 v1/v2

文件：

- `specs/v1/forecast-cost.md`
  - `source_id: spec:forecast-cost`
  - `version: 1`
  - `status: superseded`
  - v1 允许 `PARTIAL` 带数值 `value`。
- `specs/v2/forecast-cost.md`
  - 同一个 `source_id`
  - `version: 2`
  - `status: active`
  - `PARTIAL` 必须 `value: null` + `lowerBound`
  - `plannedCalls` 小于 observed 时 `INVALID`
  - `actualBill` 恒为 `NOT VERIFIED`。

M1 的版本替换语义：

- 同一 stable `source_id`；
- 新版本必须大于当前 active；
- 旧版本保留为 `superseded`，可按 `(source_id, version)` 查询；
- 重新导入旧版本抛 `SpecVersionConflict`；
- 检索只使用 active 版本，不把旧版本与新版一起召回。

## 5. 阶段 E：Context Module 接口与实现

### E1. 代码结构

```text
context_module/core/models.py        # SpecDocument / TaskState / ContextBundle 等
context_module/core/ports.py         # SpecStore / EvidenceIndex / TaskStateStore
context_module/core/errors.py
context_module/ingestion/spec_parser.py
context_module/ingestion/service.py  # 版本替换校验
context_module/retrieval/context_builder.py
context_module/adapters/seekdb/in_memory.py
context_module/adapters/seekdb/adapter.py        # M2 skeleton
context_module/adapters/powercontext/in_memory.py
context_module/adapters/powercontext/adapter.py  # M2 skeleton
context_module/api/contract.py
context_module/api/endpoints.py
```

### E2. Python 测试

```powershell
cd D:\OceanBase-2026\powercontext-minimax\minimax
C:\Users\谢开然\AppData\Local\Programs\Python\Python312\python.exe `
  -m unittest discover -s tests -t . -v
```

结果：`Ran 13 tests ... OK`，退出码 `0`。

覆盖：

- v1/v2 同 source_id；
- v2 替换 v1，v1 变 superseded；
- 旧版本重新导入被拒绝；
- context bundle 同时含 spec/code/test/task state；
- 缺少 code/test 时硬失败；
- task 绑定其他 spec 时拒绝；
- API endpoint/DTO 合同。

证据：`evidence/tests/python-context-tests.txt`。

### E3. 离线 smoke

```powershell
C:\Users\谢开然\AppData\Local\Programs\Python\Python312\python.exe `
  scripts\smoke_context.py `
  --output evidence\tests\context-smoke.json
```

退出码：`0`。

JSON 关键字段：

```json
{
  "contract_version": "minimax-context-v1",
  "spec_source_id": "spec:forecast-cost",
  "spec_version": 2,
  "code_candidates": 1,
  "test_candidates": 1,
  "task_state_loaded": true,
  "selected_spec_version": 2
}
```

## 6. 阶段 F：MiniMax Code 可用性检查（只读）

检查命令（不启动应用、不调用模型）：

```powershell
Test-Path $env:USERPROFILE\.minimax\config.yaml
Select-String -LiteralPath $env:USERPROFILE\.minimax\config.yaml `
  -Pattern 'permissionMode|defaultModel|MiniMax-M3|skipWindowsHardSafetyChecks'
Select-String -LiteralPath $env:USERPROFILE\.minimax\agents\.builtin\worker\agent.md `
  -Pattern '^tools:|read|write|edit|bash'
Get-ChildItem -Recurse -File $env:USERPROFILE\.minimax\v2\sessions -Filter 'llm-call.json' |
  Sort-Object LastWriteTime -Descending | Select-Object -First 1
```

结果：

- `config.yaml` 存在；
- `defaultModel: minimax/MiniMax-M3.1-Flash`；
- `permissionMode: bypassPermissions`；
- `skipWindowsHardSafetyChecks: false`；
- worker tools 包含 `read`、`write`、`edit`、`bash`、`task_query`、`task_output`、
  `task_stop`、`grep`、`glob`、`todowrite`；
- 最近检查的 `llm-call.json`：`model=MiniMax-M3.1-Flash`, `provider=minimax`；
- `Get-Command minimax` 找不到 CLI（退出码 `1`），说明当前是应用驱动流程，
  不能把“配置存在”当成“已经实际参与”。

结论：**本地 MiniMax Code 安装/配置可用；M1 未启动、未改码、未声称实际参与。**
实际参与和证据采集留到 M2。

## 7. 阶段 G：最终校验

| 命令 | 退出码 | 结果 |
|---|---:|---|
| `git rev-parse HEAD` | 0 | `52f5f60f...` |
| `git status --short` | 0 | 仅 `minimax/` 未跟踪；无 stage |
| `Get-FileHash ... metrics.mjs` | 0 | 源/目标哈希一致，7303 B |
| `python -m unittest ...` | 0 | 13 passed |
| `node --test tests/metrics.test.mjs` | 0 | 4 passed |
| `node --test tests/forecast-cost.test.mjs` | 1 | 6 failed（预期红） |
| `node --test` | 1 | 4 passed / 6 failed（预期红） |
| `python scripts/smoke_context.py --output ...` | 0 | JSON 生成 |
| `python -c "tomllib.load(...)"` | 0 | pyproject 可解析 |

`git status --short` 当前输出（摘要）：

```text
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
```

## 8. 阻塞 / 未做事项

1. **未接真实 seekdb**：M1 只有接口、内存参考实现和 DDL 设计；没有建表、
   没有 VECTOR/FULLTEXT 索引、没有真实查询。官方第 4 项不能判 PASS。
2. **未接真实 PowerContext**：M1 只有 `TaskStateStore` 合同和内存测试；
   没有保存到 PowerContext、没有进程重启验证。官方第 5 项不能判 PASS。
3. **MiniMax Code 未实际改码**：目标功能 `forecastCost` 仍未实现；红基线
   保持。官方第 2、6 项不能判 PASS。
4. **未做干净环境 Docker 验证**：Windows 无 Docker CLI；VM 资源有限且
   现有服务不能停。官方第 1 项只能 PARTIAL。
5. **未提交**：所有文件未 stage、未 commit、未 push、未 merge、未 tag；
   等用户下一阶段授权。

## 9. 下一步（M2，需用户另行授权）

1. 安装/启动 seekdb（优先 Windows `pylibseekdb` 本地嵌入；干净验证再上 Compose）。
2. 实现真实 `SeekDBAdapter`：DDL、事务替换、active filter、VECTOR/FULLTEXT。
3. 实现 `PowerContextAdapter`：空状态保存 → 重启 → 读取 → 继续。
4. 由 MiniMax Code 实际实现 `forecastCost`，采集 session/prompt/context/diff/log。
5. 目标测试转绿，回归通过。
6. 生成官方六项最终证据矩阵；在此之前不对外宣称已通过。