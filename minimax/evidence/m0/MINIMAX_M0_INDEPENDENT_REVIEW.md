# MiniMax × OceanBase 2026 赛题 M0 独立复审

> 复审对象：`MINIMAX_M0_AUDIT_REPORT.md`（原 M0 审计）
> 复审日期：2026-10-31
> 复审角色：独立技术审计工程师（只读，不参与开发）
> 官方依据：《规有所依——面向软件持续演进的 SDD 上下文管理系统》六项必做验收（本轮由用户给出）
> 复审结论：**REVISE**（原审计需修订；M0 NOT READY 的结论仍成立；不存在不可解决的硬阻塞）

---

## 0. 一页结论

### 0.1 最终判定

| 问题 | 结论 |
|---|---|
| 原 M0 审计是否准确？ | **不准确，需修订（REVISE）**。事实层大体可信，验收层和方案判断有实质性错误。 |
| M0 是否应判定 NOT READY？ | **是**。但不是因为“seekdb 没装、MiniMax API 401”，而是因为 `minimax/` 没有任何 SDD 产物，六项验收没有任何一项有可核验证据。 |
| 是否存在硬阻塞？ | **没有**。seekdb 可安装，MiniMax Code 可改代码，PowerContext 可用，VM 资源可通过停 Ollama 或改用 Windows 解决。 |
| 官方六项当前成绩 | **0 PASS / 6 FAIL**。其中第 2、5 项有“能力层部分就绪”，但不能算验收通过。 |
| 原报告的“0 通过 / 2 部分 / 4 不通过” | **不成立**。它把 Qoder 提交清单当成官方六项，且把基础设施就绪误算成验收通过。 |

### 0.2 五个必须纠正的点

1. **验收尺错了**：原报告第 7 节明确说“没有找到官方原文”，然后用 `qoder/SUBMISSION.md` 的提交清单重构了六项。官方六项是“能跑、MiniMax 参与、上下文正确、数据库参与、状态复用、改码有效”，与原报告的“资产/SeekDB/PowerContext/MiniMax/可复现/提交合规”不是同一套标准，六项中有四项错位。
2. **0/6 而不是 2/6**：原报告把 PowerContext 服务健康、MiniMax Code 已安装算作“部分通过”；官方验收要求的是系统行为和证据，不是基础设施存在。按官方口径，六项全部未通过。
3. **401 不是 MiniMax 参与的阻塞**：`llm_call.py` 是 MiniMax Code 之外的独立脚本，没有应用注入的凭据，401 只说明这个脚本不能直连网关。MiniMax Code 的 worker agent 明确具备 `read/write/edit/bash/grep/glob` 工具，`permissionMode: bypassPermissions`，并且历史会话实际使用过 `MiniMax-M3.1-Flash`。按六项原文，官方第 2 项指向“开发过程参与和改码记录”，没有要求产品运行时调用模型；**验收层面不需要运行时 API key**（若产品额外做运行时调用，才需要另行解决凭据）。
4. **官方没有要求 PowerContext 必须跑在 seekdb 后端**：第 4 项原文只要求“seekdb 或 OceanBase 存储工程资料或索引，实际查询结果用于任务上下文”。这可以直接由独立的 seekdb 业务库满足。原报告把“PowerContext-on-seekdb”当成关键决策，属于把手段当目标；Scheme B（seekdb 存工程资料/索引，PowerContext 独立做记忆/状态）才是低成本主路线。
5. **漏掉了两个最硬的验收点**：第 3 项的“规格更新后重新导入必须使用更新内容”和第 6 项的“修改前测试失败、修改后通过、回归通过”，原报告没有设计、没有验证，也没有识别 Qoder 模板在“更新”语义上的缺陷。Qoder 的 `ingest_text()` 按 `content_hash` 去重，内容变化会生成新 `doc_id` 并保留旧文档，默认并不是“替换旧版本”。

### 0.3 对 M1 的建议（一句话）

**不要把原报告第 7 节直接带进 M1。** 先按本复审修订验收矩阵，采用“Windows 本地开发 + Scheme B + MiniMax Code 实际改码 + Docker Compose 干净环境验证”的路线；M1 可以开始，但必须先锁定规格更新测试和红绿测试基线。

---

## 1. 复审范围、方法与限制

### 1.1 本轮做了什么

- 重新核对 Git 分支、HEAD、remote、worktree、目标分支三个提交的具体内容。
- 重新核对 `minimax/` 在所有本地/远端 ref 中的内容，以及同分支其他资产目录。
- 通过 SSH 只读检查 VM 的内存、磁盘、Python、Docker、PowerContext 容器、端口和容器资源占用。
- 只读检查 Qoder 资产（`origin/2026-competition-ecosystem:qoder/`）的架构、入库、检索、Docker 部署和验证文档。
- 只读检查 MiniMax Code 的 agent 定义、权限模式、模型配置和历史会话元数据。
- 查询 PyPI 元数据，核对 `pylibseekdb` 的 Windows/Linux wheel、Python 版本要求，以及 `powercontext[seekdb]` 的平台标记。
- 按本轮用户给出的官方六项，逐项重新判定。

### 1.2 没有做什么

- 没有修改任何代码、配置、赛题资产或原报告。
- 没有安装 seekdb、Python 依赖或任何软件。
- 没有启动/停止 VM 服务、容器或 MiniMax Code。
- 没有切换分支、reset、checkout、merge、rebase、pull、push。
- 没有读取或输出真实密钥、token、API key；MiniMax 配置只核对了模型名和权限模式，没有读取凭据值。
- 没有执行官方六项验收（没有产物可执行），因此所有“通过”都必须有证据，不能凭推断。

### 1.3 证据边界

- 官方六项以本轮用户给出的文本为准；原报告所称“官方原文缺失”在本轮已失效。
- Qoder 是同一分支上的既有资产，只能作为技术先例，不能冒充 MiniMax 赛题的验收证据。
- MiniMax Code 的 agent 定义和历史会话能证明“能力存在”，不能证明“本次 SDD 任务已经参与”。
- VM 资源是动态值；本复审测到 2.15 GiB available，与原报告的 1.8 GiB 同一量级，不构成矛盾。

---

## 2. 原报告逐项审查

### 2.1 原报告正确的部分

这些事实我独立复核后确认成立，原报告没有夸大：

| 原报告判断 | 复核结果 | 关键证据 |
|---|---|---|
| 当前 worktree 在 `ecosystem/gaode-skill-remediation`，不在目标分支 | 正确 | `git status --short --branch`；HEAD `49c0c034...` |
| 目标分支本地 `d647275c`，`origin` 为 `52f5f60f`，落后 3 个提交 | 正确 | `git rev-parse`；`git log d647275c..origin/...` |
| `minimax/` 只有 0 字节 `.gitkeep` | 正确 | HEAD、origin、target worktree 均为 `minimax/.gitkeep`；所有 ref 无其他 minimax 文件 |
| VM 未安装 seekdb，缺少 Python 3.12 | 正确 | 无 seekdb 进程/2881/2882 端口/`pylibseekdb`；Python 3.10.12，无 3.12/uv/pip3 |
| PowerContext 1.4.0 真实运行、healthy、SQLite | 正确 | 容器 `powercontext:1.4.0`，`/health/ready` 200，`DATABASE_KIND=sqlite`，Python 3.11.18 |
| PowerContext 有 113 条 OpenAPI 路径、TaskOutcome/持久化设计 | 正确 | 1.4.0 tag 的 `openapi/powercontext.yaml`；`/v1/work/outcomes/record`；SQLite 86 张表 |
| MiniMax Code 已安装、已登录、配置 M3/M3.1-Flash | 正确 | `config.yaml` 模型列表与默认模型；历史会话 `llm-call.json` 的 model 为 `MiniMax-M3.1-Flash` |
| 外部 `llm_call.py` 直连返回 401 | 正确 | `{"code":401,"message":"token is required"}`；这是独立脚本层，不是 MiniMax Code 应用层 |
| VM 约 2 GiB available、13 GB 磁盘、Ollama/Dify 等容器占用 | 数值正确 | `free -m` 2155 MiB available；`/dev/sda3` 13G free；27 个容器；Ollama 3.349 GiB |
| Qoder 文档声明 Windows 支持并使用 `pylibseekdb` | 作为文档事实正确 | `qoder/docs/runbook.md`、`requirements.txt`；本次未复跑 Qoder |

### 2.2 原报告错误或误导的部分

| 原报告位置 | 原判断 | 独立复核 | 影响 |
|---|---|---|---|
| 第 7.1、7.2 节 | 官方六项未找到，按 Qoder 提交清单重构 | 官方六项已由用户给出；重构口径与官方四项错位 | **方向性错误**，会把 M1 带向“做网站/截图/提交合规”，而不是规格上下文和红绿测试 |
| 第 7.2 节 | 0 通过 / 2 部分 / 4 不通过 | 官方口径 0 通过 / 6 不通过 | 高估 readiness，掩盖最硬的两个缺口 |
| 第 6.3、6.5 节 | 401 使 MiniMax 作为运行时依赖不可用，是主要障碍 | 401 只影响外部脚本；官方第 2 项是开发参与，worker 有写/改/执行工具，历史会话已用 M3.1-Flash | **误判阻塞**，把可用工具说成不可用 |
| 第 9.1 节 | 关键决策是“PowerContext-on-seekdb 还是独立库” | 官方第 4 项不要求 PowerContext 后端；独立 seekdb 业务库即可 | 增加不必要的迁移/镜像/资源风险 |
| 第 7 节 | 未设计“规格更新后重新导入” | 官方第 3 项明确要求；当前无实现、无测试 | **漏掉硬验收** |
| 第 7 节 | 未设计“修改前失败、修改后通过、回归通过” | 官方第 6 项明确要求；当前无测试基线 | **漏掉硬验收** |
| 第 5 节 | 把 PowerContext TaskOutcome/持久化当作任务状态主线 | TaskOutcome 是完成边界，不是可恢复的 live task；官方第 5 项要求从空状态保存、重启读取、继续使用 | 方向偏，缺任务表/恢复 API |
| 第 8 节 | VM 资源风险主要来自 Dify 栈/1.8 GiB | 当前最大占用是 Ollama 3.349 GiB；Dify 合计约 1.5 GiB；停 Ollama 后可释放到约 5.5 GiB | 风险判断不准确，容易误以为 VM 必然不够 |
| 第 9.3、9.4 节 | 资产结构以 SKILL.md、网站、6 类记忆、4 组场景为主 | 官方六项不要求网站/截图；需要的是 specs/code/tests 样本、上下文引用、任务恢复、红绿测试 | 范围偏航，成本花在非验收项 |
| 第 7.2 节第 4 项 | MiniMax 平台开发证据“部分通过” | 只有工具安装/登录，没有本次 SDD 会话和改码记录 | 不能算部分通过，只能算能力就绪 |
| 第 7.2 节第 3 项 | PowerContext 真实使用“部分通过” | 服务健康不等于资产调用，更不等于上下文正确 | 不能算部分通过 |

### 2.3 六项口径逐项对照

| 原报告项 | 原报告口径 | 官方对应项 | 对照结论 |
|---|---|---|---|
| 1 | 资产与源码 | 官方 1：能够运行 | 部分覆盖“有源码”，但官方要的是干净环境能初始化/启动/跑样例；原报告只查目录 |
| 2 | SeekDB 真实使用 | 官方 4：数据库实际参与 | 只覆盖“有 seekdb”，没覆盖“查询结果进入任务上下文”；且原报告把未安装直接判死 |
| 3 | PowerContext 真实使用 | 官方 3：上下文正确 | **错位**；官方 3 要规格/代码/测试来源和规格更新重导入，不是 PowerContext 记忆 API |
| 4 | MiniMax 平台开发证据 | 官方 2：MiniMax 实际参与 | 方向最接近，但原报告把“已安装/已登录”算部分通过，标准低于“本次任务+改码记录” |
| 5 | 可复现验证 | 官方 5：状态能够复用 | **错位**；4 组场景/截图不是“空状态保存任务→重启→读取→使用” |
| 6 | 提交合规 | 官方 6：代码修改有效 | **错位**；网站/截图/SHA 是提交材料，不是“失败测试→通过→回归”的改码有效性 |

第 3、5、6 项与原报告口径完全错位；第 4 项方向接近，但原报告的标准低于“本次任务+改码记录”；第 1、2 项只是部分覆盖。原报告自己在 7.1 节承认“不是官方原文”，因此不能把它的“2 项部分通过”当作官方验收结果。

### 2.4 对原报告结论的评价

原报告最后的 **“M0 不通过，禁止直接进入提交”** 是正确的；但它给出的理由需要改写：

- 原报告说“没有运行时闭环：seekdb 未安装、MiniMax 外部调用 401、PowerContext 未被资产接入”。
- 更准确的表述是：**没有 SDD 产物；没有规格/代码/测试三类来源的上下文；没有规格更新替换；没有任务保存/重启读取；没有红绿测试；没有 MiniMax 本次任务的改码记录。** seekdb 未安装和 401 只是待办事项，不是不可逾越的阻塞。

因此本复审的最终选择是 **REVISE**，不是 APPROVE，也不是 BLOCKED。

---

## 3. 官方六项验收标准重新评估

### 3.1 官方原文（本轮依据）

1. **能够运行**：干净环境可以初始化、启动并执行验证样例。
2. **MiniMax 实际参与**：有本次任务、上下文和实际代码修改记录。
3. **上下文正确**：输出包含有效规格、代码和测试来源；规格更新后重新导入，必须使用更新内容。
4. **数据库实际参与**：seekdb 或 OceanBase 存储工程资料或索引，实际查询结果用于任务上下文。
5. **状态能够复用**：从空状态保存任务，重启模块后读取并使用。
6. **代码修改有效**：修改前目标功能测试因功能未实现而失败，修改后通过，回归测试通过。

> 六项全部通过才取得 20 分。以下判定只针对“当前仓库 + 当前环境”的可核验状态，不把“未来可做”算作通过。

### 3.2 重新判定矩阵

| # | 官方要求 | 当前可核验证据 | 验收判定 | 能力/环境就绪 |
|---|---|---|---|---|
| 1 | 能够运行：干净环境初始化、启动、跑样例 | `minimax/` 只有 `.gitkeep`；无源码、无依赖声明、无 runbook、无样例；无法启动任何 MiniMax 产物 | **FAIL** | 低：需要从零实现 |
| 2 | MiniMax 实际参与：本次任务、上下文、实际代码修改记录 | MiniMax Code 具备 `read/write/edit/bash` 等工具，权限为 `bypassPermissions`；历史会话用过 M3.1-Flash；但没有本次 SDD 会话、没有 `minimax/` 改码、没有开发记录 | **FAIL** | 中：工具可用，尚未用于本任务 |
| 3 | 上下文正确：有效规格/代码/测试来源；规格更新后重导入使用新内容 | 没有上下文 API、没有三类来源、没有引用、没有规格版本/替换逻辑；Qoder 只有文档检索，且默认更新会保留旧文档 | **FAIL** | 低：需要新建链路 |
| 4 | 数据库实际参与：seekdb/OceanBase 存工程资料或索引，查询结果进入上下文 | 没有任何 seekdb/OceanBase 实例、表、索引、查询；PowerContext 是 SQLite，不能替代第 4 项 | **FAIL** | 中：wheel 可装，方案可落地 |
| 5 | 状态能够复用：空状态保存任务，重启模块后读取并使用 | PowerContext 有持久化 SQLite 和 TaskOutcome 设计，但没有 SDD 任务表/保存/重启/读取测试；TaskOutcome 是完成边界，不是 live task | **FAIL** | 中：可构建，需专门设计 |
| 6 | 代码修改有效：修改前目标测试失败，修改后通过，回归通过 | 没有目标功能、没有测试、没有失败→通过记录、没有回归记录 | **FAIL** | 低：需要先建测试基线 |

**汇总：0 PASS / 0 PARTIAL（按验收口径）/ 6 FAIL。**

如果单独看“能力就绪”，第 2、5 项可以标为 PARTIAL；但官方验收要求的是已发生的系统行为和证据，不能把“工具已安装/服务健康”算成 PARTIAL。原报告的“2 项部分通过”正是混淆了这两层。

为什么这里不把第 2、5 项写成 NOT VERIFIED：这两项不是“环境暂时无法测”，而是“官方要求的记录/任务行为根本没有发生”。能力存在只说明 M1 可做，不说明当前验收可过。若平台坚持把“未执行”单列，可以把第 2、5 项标为 NOT VERIFIED，但同样不能计为通过或部分通过。

### 3.3 逐项说明

#### 第 1 项：能够运行 —— FAIL

`minimax/` 在所有相关 ref 中只有 0 字节 `.gitkeep`。没有 `pyproject.toml`/`requirements.txt`、没有 app、没有 README/runbook、没有 sample-data、没有测试。评审在干净环境里无法初始化、启动或执行任何验证样例。

Qoder 的 Docker Compose 能跑，但那是 `qoder/` 资产，不是 `minimax/` 产物；不能拿别的赛题资产替本赛题交卷。

#### 第 2 项：MiniMax 实际参与 —— FAIL（能力层可用）

能力证据是真实的：

- `%USERPROFILE%\.minimax\agents\.builtin\worker\agent.md` 的工具列表包含 `read`、`write`、`edit`、`bash`、`grep`、`glob`、`todowrite`、`task_query`、`task_output`、`task_stop`、`web_fetch`、`website_deploy`。
- `%USERPROFILE%\.minimax\config.yaml` 的 `permissionMode: bypassPermissions`，没有把写文件/执行命令锁死。
- 历史会话的 `llm-call.json` 中 model 为 `MiniMax-M3.1-Flash`，说明 MiniMax Code 确实调用过该模型。
- 主 agent `mavis/agent.md` 明确写着“You run inside MiniMax Code... software engineering tasks”，并按 coding 模式工作。

但官方第 2 项要的是“本次任务、上下文、实际代码修改记录”。当前没有：

- 没有本次 SDD 任务的 MiniMax Code 会话；
- 没有 MiniMax 对 `minimax/` 文件的写入/编辑记录；
- 没有开发记录（任务拆解、上下文、改动文件、验证结果）；
- 没有会话截图/UID。

因此验收是 FAIL。原报告把“已安装/已登录”算部分通过，标准放低了；但它把 401 当阻塞，方向又错了。401 只影响 `llm_call.py` 这种脱离应用上下文的独立脚本；MiniMax Code 应用自身有登录态和模型配置，实际开发不需要外部 API key。

#### 第 3 项：上下文正确 —— FAIL

官方要求三件事：

1. 输出包含**有效规格、代码和测试**三类来源；
2. 规格更新后**重新导入**；
3. 必须使用**更新后的内容**，不能继续召回旧版本。

当前 `minimax/` 没有任何上下文链路，三类来源都没有。Qoder 的文档检索只能作为“seekdb 能存文档并返回块级引用”的技术先例，不能证明：

- 代码来源（文件、行号、符号）能进入上下文；
- 测试来源（测试文件、断言、通过/失败）能进入上下文；
- 规格更新会替换旧块，而不是保留两份。

更关键的是，Qoder 的默认入库不是替换语义。`qoder/app/ingest.py` 的 `ingest_text()` 先按 `content_hash` 查重；内容变了就生成新的 `doc_id` 并插入，旧文档不会自动删除。`delete_document()` 存在，但默认上传路径没有调用它。因此直接照搬 Qoder 的入库逻辑，会在“规格更新”验收上失败：旧规格仍可能被检索到。

#### 第 4 项：数据库实际参与 —— FAIL

当前没有 seekdb 或 OceanBase：

- VM 内无 seekdb 进程，无 2881/2882 监听；
- 无 `pylibseekdb`；
- PowerContext 容器内也没有 `pylibseekdb`；
- 没有业务表、没有 VECTOR/FULLTEXT 索引、没有查询结果进入上下文。

PowerContext 的 SQLite 不能替代第 4 项。官方要求的是 seekdb 或 OceanBase 实际存储工程资料或索引，并且查询结果用于任务上下文；PowerContext 的 SQLite 只是它自己的记忆存储。

但这不是硬阻塞：`pylibseekdb` 有 Windows/Linux wheel，Python 3.12 可装；Qoder 已经给出嵌入式 seekdb + VECTOR + FULLTEXT + 结构化过滤的可用模式。M1 可以直接采用 Scheme B。

#### 第 5 项：状态能够复用 —— FAIL（能力层部分就绪）

PowerContext 1.4.0 确实有持久化设计：

- SQLite 数据卷；
- `pc_artifact_processing_intents`、leases、source cursors 等持久化结构；
- `/v1/work/outcomes/record` 的 TaskOutcome（status、checks、remaining_work）。

但这些不等于官方第 5 项：

- TaskOutcome 是任务完成/阶段结果的记录，不是“从空状态创建任务、保存当前进度、重启后加载并继续”的 live task store；
- 没有 `tasks` 表、没有任务 ID 的保存/读取 API、没有重启后的恢复测试；
- PowerContext 当前的数据是别的用途（35 条 sources/artifacts、450 条 access audit），不能证明 MiniMax 任务状态；
- 原报告没有做“空状态→保存→重启→读取→使用”的实测（因为会违反不停止服务约束）。

因此验收 FAIL。可行设计是在 seekdb 里建 `tasks`/`task_events` 表，或单独的任务状态模块；PowerContext 可以作为记忆/上下文辅助，但不要把 TaskOutcome 当成完整任务状态机。

#### 第 6 项：代码修改有效 —— FAIL

当前没有：

- 目标功能；
- 目标功能的测试；
- 修改前失败的测试输出；
- 修改后通过的输出；
- 回归测试输出；
- MiniMax 实际修改该功能的 diff/会话记录。

官方第 6 项是一个过程性验收：先有一个因“功能未实现”而失败的目标测试，再由 MiniMax 修改代码使其通过，并且回归测试通过。只写一个“实现完成”的说明不算。M1 必须显式建立 red→green 基线。

---

## 4. Git 基线复核与建议

### 4.1 当前 Git 事实

| 项目 | 值 |
|---|---|
| 当前 worktree | `D:\OceanBase-2026\powercontext-ecosystem` |
| 当前分支 | `ecosystem/gaode-skill-remediation` |
| 当前 HEAD | `49c0c034d08de86f40e4598beaf622c5f5a114b1` |
| 当前 upstream | 无（`fatal: no upstream configured`） |
| 当前未跟踪文件 | `MINIMAX_M0_AUDIT_REPORT.md`（以及本轮新增的复审文件） |
| 当前分支相对目标分支 | 17 个文件、3689 行插入，全部在 `gaode/` |
| 目标 worktree | `D:\OceanBase-2026\powercontext` |
| 目标本地分支 | `2026-competition-ecosystem` = `d647275c308e09b7b623f322a26f5c4e85734fb0` |
| 目标 upstream | `upstream/2026-competition-ecosystem` = `d647275c...` |
| 目标 origin | `origin/2026-competition-ecosystem` = `52f5f60f08cf7eeda54abcb63cd60d0ca14a2816` |
| 目标 worktree 未跟踪文件 | `M0_ENVIRONMENT_REPORT.md`、`DIFY_HANDOVER_AUDIT.md`、`dify/*` |
| remote | `origin` = `https://github.com/xkr66607/oceanbase-2026-powercontext.git`；`upstream` = `https://github.com/oceanbase/powercontext.git` |

### 4.2 三个未同步提交的具体内容

`d647275c..origin/2026-competition-ecosystem` 三个提交全部只改 `qoder/`：

| 提交 | 说明 | 范围 |
|---|---|---|
| `b26bb78c` | `feat(qoder): 溯源 SourceTrail — seekdb 混合检索 + PowerContext 长期记忆` | qoder 主体源码、示例数据、部署、文档 |
| `31c54099` | `docs(qoder): 更新运行说明与实测口径，刷新站点截图` | qoder README/runbook/architecture/validation/compose/site 截图 |
| `52f5f60f` | `docs(qoder): 回填 qoder 资产提交号` | qoder `SUBMISSION.md` 一行 |

合计 50 个文件、6520 行插入，全部在 `qoder/` 下；没有修改 `minimax/`、`gaode/`、`dify/`、`stepfun/`，也没有修改 PowerContext 源码。

### 4.3 `minimax/` 与同分支资产

- `HEAD`、`origin/2026-competition-ecosystem`、目标 worktree 的 `minimax/` 都只有 `minimax/.gitkeep`（0 字节）。
- `git log --all -- minimax/` 只有初始化提交 `d647275c`。
- 遍历本地/远端 refs，没有任何 ref 在 `minimax/` 下包含 `.gitkeep` 之外的文件。
- `origin/2026-competition-ecosystem` 根目录只有 `dify`、`gaode`、`minimax`、`qoder`、`stepfun` 五个目录；除 `qoder/` 外，其余都是 `.gitkeep`。
- 当前 worktree 的 `qoder/`、`dify/`、`stepfun/` 是空目录（`.gitkeep`），`gaode/` 是当前分支的资产。
- 目标 worktree 的 Dify 文件是未跟踪文件，不在目标分支树中；不能把它们当成已提交资产，也不能在基线操作中清理。

### 4.4 对原报告 Git 部分的评价

原报告的 Git 结论基本正确：当前 worktree 不在目标分支、目标本地落后 origin 3 个提交、`minimax/` 为空、目标 worktree 有 Dify 未跟踪文件。这些足以支持“新建专用 worktree”的建议。

需要补充的两点：

1. 当前 worktree 根目录不是“只有 gaode/”，还有空的 `qoder/`、`dify/`、`stepfun/` 目录；但它们没有资产，不构成混淆风险。原报告如果表述为“当前工作区只有 gaode 资产”更准确。
2. 三个未同步提交全部是 Qoder 资产，不是官方上游更新；因此从 `origin` 建基线不会把 MiniMax 资产和其他赛题混在一起，反而能保留 Qoder。不要把“落后 3 个提交”当成必须 rebase 的理由。

### 4.5 安全的开发基线建议

**建议基线：`origin/2026-competition-ecosystem` = `52f5f60f`。**

理由：

- 这是当前最新的目标分支远端，包含 Qoder 资产，不丢已有成果；
- `minimax/` 在该提交仍是空目录，适合从零添加；
- 不需要 reset/rebase/pull，也不需要动目标 worktree 的 Dify 未跟踪文件；
- 与官方/个人提交链保持一致，最终提交 SHA 清晰。

M1 建议命令（本轮不执行）：

```powershell
git -C D:\OceanBase-2026\powercontext worktree add `
  D:\OceanBase-2026\powercontext-minimax `
  -b ecosystem/minimax-sdd `
  origin/2026-competition-ecosystem
```

需要说明的边界：

- 不要用 `D:\OceanBase-2026\powercontext` 作为开发 worktree：它有 Dify 未跟踪文件，且当前 checkout 在目标分支上；在其上开发容易把 Dify 文件混入 `git status`。
- 不要用当前 `powercontext-ecosystem` worktree：它在 Gaode 分支，且已有报告文件；在其上开发会污染 Gaode 分支。
- 不要执行 reset/checkout/merge/rebase/pull/push；上述 `worktree add` 只是新建工作树和分支，不改现有分支。
- 最终是否把 `ecosystem/minimax-sdd` 合回 `2026-competition-ecosystem`，取决于平台是否强制分支名。若平台只认 40 位 SHA，专用分支的 SHA 即可；若强制分支名，M1 末尾在受控步骤中 fast-forward/merge，并先确认 Dify 未跟踪文件不被带走。
- 提交前只允许 `minimax/` 变更；`qoder/`、`gaode/`、`dify/`、`stepfun/` 和 PowerContext 源码都不应出现在 diff 中。

---

## 5. SeekDB 最优架构建议

### 5.1 官方是否要求 PowerContext 必须使用 SeekDB？

**按本轮给出的六项原文：不要求。**

第 4 项只说：

> 数据库实际参与：seekdb 或 OceanBase 存储工程资料或索引，实际查询结果用于任务上下文。

它约束的是“工程资料或索引存在 seekdb/OceanBase 中，并且查询结果进入上下文”，没有说：

- PowerContext 必须把 `DATABASE_KIND` 切成 `seekdb`；
- PowerContext 必须和 seekdb 在同一个进程/容器；
- 必须使用 VECTOR/FULLTEXT（这是加分能力，不是六项的字面要求）；
- 必须使用 PowerContext 才能做上下文管理（六项没有点名 PowerContext）。

因此，原报告把“PowerContext-on-seekdb”作为关键决策，是把实现手段当成了验收目标。Scheme B 在字面上直接满足第 4 项。

### 5.2 方案 A 与方案 B

| 维度 | 方案 A：PowerContext 迁移到 seekdb 后端 | 方案 B：seekdb 存工程资料/索引，PowerContext 独立 |
|---|---|---|
| 第 4 项符合性 | 符合 | **直接符合** |
| 第 3 项上下文 | 不自动解决，仍要自己做三类来源和更新替换 | 同样要自己做，但数据模型更自由 |
| 第 5 项状态 | PowerContext 内部表可存一部分，但不是现成任务表 | 可在 seekdb 建 `tasks`/`task_events`，更直观 |
| 平台限制 | `powercontext[seekdb]` 的 `pylibseekdb` 依赖只在 Linux/darwin 标记；Windows 不可用 | `pylibseekdb` 直接有 Windows/Linux wheel |
| 部署复杂度 | 需重建镜像、迁移、初始化 seekdb、处理版本/extra | 应用内嵌 seekdb + PowerContext 官方 SQLite 镜像 |
| 资源风险 | PowerContext + seekdb 同容器/同机，内存/磁盘更高 | 两个轻量容器，资源可控 |
| 干净环境复现 | 需要更多步骤和镜像构建 | Docker Compose 两条服务即可 |
| 规格更新替换 | 仍需自己写替换逻辑，不会因换后端自动解决 | 仍需自己写，但 schema 由自己控制 |
| 失败回滚 | 迁移失败影响 PowerContext 全部功能 | seekdb 业务库失败不影响记忆服务 |
| 推荐度 | 仅在官方明确要求 PowerContext-on-seekdb 时 | **默认推荐** |

**结论：Scheme B 是主路线；Scheme A 只在“官方书面要求 PowerContext 自身必须用 seekdb”时启用。** 当前六项没有这个要求。

### 5.3 Scheme B 的最小架构

```text
specs/ + src/ + tests/  (工程资料)
        │
        ▼
  ingest（解析/切块/版本）
        │
        ▼
  seekdb（嵌入式 pylibseekdb）
    sources：source_key, source_type(spec/code/test), path, line_start/end, version, commit_sha, content_hash, is_current
    chunks：source_id, seq, heading, content, embedding VECTOR(1024), FULLTEXT ngram
    tasks：task_id, objective, status, spec_version, context_snapshot, changed_files, test_status
    task_events：task_id, event_type, payload, created_at
        │
        ▼
  retrieval（向量 + 全文 + source_type 过滤 + 每类配额）
        │
        ▼
  context builder（规格/代码/测试三类引用 + 任务状态）
        │
        ├── /api/context → JSON（含 citations、trace、task_state）
        └── MiniMax Code / 确定性回答（可选）
        │
        ▼
  PowerContext（可选）：scope、memory、context/prepare；SQLite 持久化
```

关键设计点：

1. **三类来源必须显式区分**：`source_type` 至少为 `spec`、`code`、`test`。检索不能只取 top-k 后碰运气，应该按类型配额（例如 spec 3、code 5、test 3），确保上下文同时包含三类来源。
2. **代码/测试要带位置**：`repo_path`、`line_start`、`line_end`、`symbol`、`commit_sha`；引用格式如 `[C1] src/foo.py:42-58`、`[T1] tests/test_foo.py:30-44`。
3. **规格更新要替换旧版本**：`source_key` 稳定（例如 `spec:checkout`），更新时在同一事务内删除旧 chunks、更新 source 的 version/content_hash、插入新 chunks；检索只取 `is_current=1`。不要只按 `content_hash` 追加新文档。
4. **查询结果必须进入上下文**：`/api/context` 返回 `evidence[]`（chunk_id、source_type、path、line、score、text），context builder 用这些块组装任务上下文；不是只把检索结果展示在页面上。
5. **可核对来源**：`chunk_id` 能回查 seekdb 行；`trace` 记录向量/全文候选数、过滤条件、耗时；测试断言上下文 JSON 含三类引用。
6. **任务状态独立**：`tasks` 表存任务目标、状态、当前规格版本、上下文快照、改动文件、测试状态；`task_events` 追加事件。PowerContext 只作为记忆/上下文辅助，不承担 live task store。

### 5.4 规格更新后重新导入的正确语义

官方第 3 项会重点看“更新后是否还用旧内容”。建议测试：

1. 初始规格 `specs/checkout.md` v1：“库存不足时禁止下单”。
2. 入库后问“库存不足时能否下单？”上下文应包含 v1 的规格块、对应代码、对应测试。
3. 把规格改为 v2：“库存不足时允许缺货下单，但需标记缺货”。
4. 用同一个 `source_key` 重新导入；`sources.version` 从 1 变 2，旧 chunks 删除或标记非 current。
5. 再问同一个问题；上下文必须包含 v2 文本，且不包含 v1 的旧结论；数据库查询只返回 current 版本。
6. 断言：`old_text not in context`、`new_text in context`，并记录 SQL/行数/引用。

Qoder 的 `ingest_text()` 不能直接满足第 3–6 步：它按 `content_hash` 去重，内容变了会插入新 `doc_id`，旧文档仍在。若复用 Qoder，必须新增“按稳定 source_key 替换”的逻辑，或在导入前显式 `delete_document(old_doc_id)`。

### 5.5 干净环境复现

推荐资产自带 `deploy/docker-compose.yml`：

- `app`：Python 3.12-slim，安装 `pylibseekdb` + FastAPI，内嵌 seekdb，挂载 `app-data`；
- `powercontext`：官方 `powercontext` 镜像（SQLite），挂载 `powercontext-data`；
- 健康检查：`/api/health`、`/health/ready`；
- 首次启动自动建库、建索引、导入 sample-data（spec/code/test 样本）；
- 固定端口（如 8080/8001），避免与 VM 现有 18000 冲突；
- `docker compose up --build` 一条命令可复现。

Qoder 的 compose 已经证明这个形态可行：`qoder/deploy/docker-compose.yml` 使用 `python:3.12-slim`、`pylibseekdb`、PowerContext SQLite，`AUTO_SEED=true`，两个容器即可。MiniMax 应复用这个形态，但把 sample-data 换成 SDD 的规格/代码/测试样本。

### 5.6 Qoder 先例的边界

Qoder 是“技术先例”，不是“验收替身”：

- 它证明 seekdb 可以在 Windows/Linux 上嵌入运行，支持 `VECTOR(1024)`、HNSW、ngram FULLTEXT、结构化过滤、块级引用；
- 它证明 PowerContext SQLite + seekdb 业务库可以共存；
- 它证明 Docker Compose 可以做干净环境；
- 但它没有证明 SDD 三类来源、规格更新替换、任务恢复、红绿测试；
- 它的 `ingest_text()` 更新语义有上述缺陷，不能直接复制；
- 它的验证文档是人工样例，不是官方第 6 项要求的自动化 red→green 测试。

---

## 6. MiniMax 接入可行性

### 6.1 能力证据：MiniMax Code 可以改代码

这不是推断，而是本地 agent 定义明确写出的：

| 证据 | 内容 | 意义 |
|---|---|---|
| `%USERPROFILE%\.minimax\agents\.builtin\worker\agent.md` | tools 包含 `read`、`write`、`edit`、`bash`、`grep`、`glob`、`todowrite`、`task_query/task_output/task_stop`、`web_fetch`、`website_deploy` | worker 具备读写文件、执行命令、跑测试的能力 |
| `%USERPROFILE%\.minimax\config.yaml` | `permissionMode: bypassPermissions` | 没有把写文件/执行命令锁死 |
| `%USERPROFILE%\.minimax\agents\.builtin\mavis\agent.md` | coding 模式下明确是 MiniMax Code 的软件工程 agent | 主 agent 可以承担开发任务 |
| `%USERPROFILE%\.minimax\agents\.builtin\verifier\agent.md` | 只有 read/grep/glob/bash，明确“不要修改被审对象” | 可用于独立验证，不会误改代码 |
| 历史会话 `llm-call.json` | model = `MiniMax-M3.1-Flash` | 应用层确实调用过该模型，不是只有配置 |
| 历史会话 `messages.jsonl` | 269 条消息，含 tool 调用记录 | 会话会保留任务上下文和工具轨迹 |

### 6.2 401 的真实范围

`llm_call.py` 的 401 发生在独立脚本直接访问 `https://agent.minimax.cn/mavis/api/v1/llm/v1` 时，返回：

```json
{"code":401,"message":"token is required"}
```

这说明：

- 脚本没有拿到 MiniMax Code 应用注入的凭据；
- 这不等于 MiniMax Code 应用不能调用模型；
- 这不影响 worker 的 `write/edit/bash` 工具；
- 这不影响官方第 2 项，因为第 2 项要的是开发参与，不是产品运行时模型调用。

原报告在 6.5 节写“MiniMax 模型作为资产运行时依赖当前不可用”，这句话本身没错；但它把“运行时依赖”与“官方第 2 项”混在一起，进而把 401 当成参与阻塞，这是错误的。

### 6.3 官方第 2 项的正确做法

按六项原文，第 2 项只需要：

1. **本次任务**：在 MiniMax Code 里创建/打开 SDD 任务，任务目标、范围、验收标准明确；
2. **上下文**：把官方六项、样例规格/代码/测试、失败测试输出提供给 MiniMax；
3. **实际代码修改记录**：MiniMax 通过 worker 写入/编辑 `minimax/` 文件，运行测试，留下会话轨迹、diff、测试日志；
4. **可提交证据**：`docs/minimax-dev-record.md`、会话截图/UID、关键 prompt、改动文件清单、red→green 日志。

不需要：

- 不需要把 MiniMax API key 写进产品；
- 不需要产品运行时调用 MiniMax；
- 不需要外部 `llm_call.py`；
- 不需要把 MiniMax 作为在线服务依赖。

如果产品想加一个可选的 MiniMax 运行时回答，可以作为加分项；但六项验收不要求，且不能因此把离线确定性链路弄坏。

### 6.4 当前缺口

- 没有本次 SDD 的 MiniMax Code 会话；
- 没有 `minimax/` 写/改记录；
- 没有开发记录/截图/UID；
- 没有 red→green 测试日志。

因此第 2 项目前是 FAIL，不是 PARTIAL；工具能力是 PARTIAL/PASS，但验收证据为零。

---

## 7. 环境资源与部署风险

### 7.1 VM 实测

| 项目 | 实测 |
|---|---|
| 内存 | 7894 MiB total；5413 used；2155 available；swap 3897 total / 2309 used |
| CPU | 4 vCPU |
| 磁盘 | `/dev/sda3` 59G，43G used，13G free（78%） |
| 容器 | 27 个 |
| 最大内存容器 | `ollama` 3.349 GiB（43.44%） |
| Dify 合计 | 约 1.5 GiB（api 779.6 MiB + worker/plugin/web/db 等） |
| PowerContext | 64.57 MiB |
| Docker | 29.7.2；Compose v5.5.0 |
| Python | 3.10.12；无 3.12、无 uv、无 pip3 |
| 端口 | 8080/8001/8000 空闲；18000 为现有 PowerContext |

### 7.2 Windows 实测

| 项目 | 实测 |
|---|---|
| 内存 | 23.8 GB total；10.6 GB free |
| 磁盘 | C: 52.9 GB free；D: 48.3 GB free |
| Python | 3.12.9；pip 26.1.2；venv 可用 |
| Docker | 未安装 |
| `pylibseekdb` | 未安装（`find_spec` 返回 None） |
| PyPI wheel | `pylibseekdb-1.4.0.post2-cp312-abi3-win_amd64.whl`，62.9 MB |

### 7.3 资源估算

- Python 3.12 + venv + 应用依赖 + `pylibseekdb`：磁盘约 0.5–1 GB，VM 13 GB 足够。
- Qoder 的 Docker 口径是 **4 GB 可用内存 / 5 GB 磁盘**；这不是 seekdb 的官方硬指标，但可作为最低风险参考。
- VM 当前 2.15 GB available，低于 4 GB；但 Ollama 一项就占 3.35 GB。停掉 Ollama 后可释放到约 5.5 GB，足以跑两个轻量容器。
- 因此 VM 不是“必然不够”，而是“当前被 Ollama 占满”；是否能在 M1 停 Ollama 取决于它是否被其他赛题/Dify 使用，需要用户批准。
- Windows 10.6 GB free、Python 3.12 已就绪，是更安全的本地开发环境；缺点是没 Docker，干净环境验证要回到 VM 或另装 Docker（本轮不装）。

### 7.4 干净环境的要求

官方第 1 项要求“干净环境可以初始化、启动并执行验证样例”。当前 VM 有 27 个容器（Dify、Harbor、Portainer、Ollama、PowerContext），**不是干净环境**。因此：

- 资产必须自带 Docker Compose（或等价的从零脚本），不能依赖 VM 上已有的容器/数据/端口；
- 验证时用独立的 compose project name、独立 volumes、固定端口；
- 最好在一台干净 VM 或干净 Docker 环境跑一遍 `docker compose up --build`；
- 如果只能在当前 VM 验证，至少用独立 compose project + 独立端口，并记录“宿主还有其他容器”的事实；
- 不要把现有 PowerContext 的 18000 端口、SQLite 数据或 Dify 栈当作资产的一部分。

### 7.5 对原报告资源判断的修正

原报告说“VM 只有 1.8 GiB 可用内存，且 Dify 栈不能被随意停”，方向是保守的，但归因不准确：

- 当前最大占用是 Ollama（3.35 GB），不是 Dify（约 1.5 GB）；
- 停 Ollama 的收益远大于停 Dify；
- 如果 Ollama 不能被停，VM 当前确实不够；如果可停，VM 足够跑 Scheme B；
- 所以这是**条件性风险**，不是硬阻塞；M1 应先做资源决策，而不是直接判死 VM。

---

## 8. M0 是否应该判定 NOT READY

### 8.1 结论

**应该判定 NOT READY。** 理由不是“环境不可能”，而是“没有任何可评审的 SDD 产物和验收证据”：

- 第 1 项：`minimax/` 为空，无法运行；
- 第 2 项：没有 MiniMax 本次任务的改码记录；
- 第 3 项：没有规格/代码/测试上下文，没有更新替换；
- 第 4 项：没有 seekdb/OceanBase 实际参与；
- 第 5 项：没有任务保存/重启读取；
- 第 6 项：没有红绿测试。

六项全 FAIL，M0 当然 NOT READY。

### 8.2 但原报告的“NOT READY 理由”要改

原报告的理由是“seekdb 未安装、MiniMax 外部 401、PowerContext 未接入”。这些是待办，不是不可解决：

- seekdb：Windows/Linux wheel 可装，Scheme B 不需要 PowerContext-on-seekdb；
- MiniMax：Code 可改代码，401 只影响外部脚本；
- PowerContext：服务健康，可作为可选记忆/状态辅助；
- VM：停 Ollama 或改用 Windows 可解决资源；
- Git：新建 worktree 即可，不需要 reset/rebase。

所以正确的表述是：

> **M0 NOT READY：因为 SDD 系统尚未开始实现，六项验收均无证据；不是因为环境存在不可逾越的硬阻塞。**

### 8.3 最终复审选择

| 选项 | 是否适用 | 理由 |
|---|---|---|
| APPROVE | 不适用 | 原报告的六项矩阵、2/6 判定、401 阻塞、PowerContext-on-seekdb 关键决策都需要修订；直接按原报告执行会把 M1 带偏 |
| REVISE | **适用** | M0 NOT READY 的结论正确，但验收尺、方案判断、证据和计划需要重写；没有硬阻塞 |
| BLOCKED | 不适用 | seekdb 可安装、MiniMax Code 可改码、PowerContext 可用、VM 资源可释放；没有无法解决的外部依赖 |

**最终：REVISE。**

---

## 9. 进入 M1 前必须解决的问题

这些不是“硬阻塞”，但必须在写代码前定下来，否则会重复返工：

| # | 问题 | 建议决定 | 验收影响 |
|---|---|---|---|
| 1 | 用哪套验收标准 | 只用本轮官方六项；删除原报告第 7 节的重构矩阵 | 全局 |
| 2 | 基线 SHA | `origin/2026-competition-ecosystem` = `52f5f60f`；新 worktree 开发 | Git/提交 |
| 3 | 环境 | Windows 本地开发；VM Docker Compose 做干净环境验证；VM 需停 Ollama 或换干净 VM | 第 1 项 |
| 4 | 架构 | Scheme B：seekdb 存工程资料/索引/任务；PowerContext SQLite 可选做记忆 | 第 3/4/5 项 |
| 5 | 规格更新语义 | 稳定 `source_key` + 事务替换 + version/current；测试旧内容消失、新内容出现 | 第 3 项 |
| 6 | 红绿测试 | 先写目标测试并让它因未实现而失败；MiniMax 改码后通过；再跑回归 | 第 6 项 |
| 7 | MiniMax 证据 | 用 MiniMax Code worker 实际改 `minimax/`；保存会话/UID/截图/dev record | 第 2 项 |
| 8 | 范围 | 只改 `minimax/`；不碰 `qoder/`、`gaode/`、`dify/`、`stepfun/`、PowerContext 源码 | 提交合规 |
| 9 | 运行时模型 | 默认离线/确定性；不把 MiniMax API key 作为运行依赖 | 降低风险 |
| 10 | 最终提交 | 只提交 `minimax/`；40 位 SHA；确认分支名要求 | 提交 |

关于第 3 项，如果 Ollama 不能被停，直接改用 Windows 本地开发 + 另找干净 Docker 环境验证；不要为了省事去停 Dify/Harbor 等别的赛题依赖。

关于第 4 项，如果平台另有书面要求“PowerContext 必须用 seekdb 后端”，再启用 Scheme A；当前六项没有这个要求，不要提前做。

---

## 10. 最小成本实施路线

### 10.1 范围原则

先做“六项最小闭环”，不要先做网站、截图、SKILL.md 包装、6 类记忆、复杂 UI。官方六项没有要求项目网站；网站/截图是提交材料，可在闭环跑通后补。

### 10.2 阶段计划

| 阶段 | 工作 | 产出 | 预计 |
|---|---|---|---|
| P0 | 新建 worktree；建 `minimax/` 骨架；写 spec/code/test 样例；写目标测试并确认失败 | 分支、样例、失败日志、基线 SHA | 0.5 天 |
| P1 | seekdb schema（sources/chunks/tasks/task_events）；入库；VECTOR+FULLTEXT；检索 | 可查询的 seekdb、`SHOW INDEX`、行数 | 1 天 |
| P2 | 上下文构建（spec/code/test 三类引用）；规格更新替换；`/api/context` | 上下文 JSON、trace、更新前后对比 | 0.5–1 天 |
| P3 | 任务保存/读取/重启恢复；MiniMax Code 实际改码；红绿测试 + 回归 | 任务恢复日志、MiniMax dev record、测试日志 | 1 天 |
| P4 | Docker Compose；runbook；validation；干净环境复现；截图/提交材料 | 一条命令可跑、六项证据表 | 0.5–1 天 |

总计约 3–4 天；如果只做最小闭环，P4 的网站/美化可以压缩。

### 10.3 最小资产结构

```text
minimax/
  README.md
  pyproject.toml 或 requirements.txt
  deploy/
    docker-compose.yml
    App.Dockerfile
    PowerContext.Dockerfile        # 可选；也可直接用官方镜像
  app/
    main.py                        # FastAPI：health/ingest/context/tasks/trace
    db.py                          # pylibseekdb 连接与 schema
    ingest.py                      # spec/code/test 解析、切块、版本替换
    retrieval.py                   # 向量 + 全文 + source_type 过滤
    context.py                     # 三类引用 + 任务状态
    tasks.py                       # 任务保存/读取/恢复
  sample-data/
    specs/checkout.md              # v1，可更新为 v2
    src/checkout.py                # 目标功能（先 stub）
    tests/test_checkout.py         # 目标测试（先失败）
    manifest.json
  tests/
    test_ingest.py
    test_retrieval.py
    test_context.py
    test_spec_update.py
    test_task_restart.py
  docs/
    runbook.md
    validation.md
    architecture.md
    minimax-dev-record.md          # 会话/UID/截图/改动
  scripts/
    query_seekdb.py
    verify_six_items.py
```

### 10.4 六项证据映射

| 官方项 | 最小证据 |
|---|---|
| 1 能跑 | `docker compose up --build`；`/api/health` 200；`docs/runbook.md` 从零步骤；干净卷启动 |
| 2 MiniMax 参与 | MiniMax Code 会话 ID/截图；`minimax-dev-record.md`；`minimax/` 的 diff；red→green 测试日志 |
| 3 上下文正确 | `/api/context` 返回 spec/code/test 三类引用；`citations` 含 path/line；规格 v1→v2 后旧文本消失、新文本出现 |
| 4 数据库参与 | `SHOW INDEX FROM chunks` 含 FULLTEXT/VECTOR；`SELECT COUNT(*)`；`trace` 显示 seekdb 查询；`chunk_id` 可回查 |
| 5 状态复用 | 空卷启动→创建任务→保存→重启 app→`GET /api/tasks/{id}` 返回同一任务；下一次 `/api/context` 使用该任务状态 |
| 6 改码有效 | 修改前目标测试失败（因 stub/未实现）；MiniMax 修改后目标测试通过；全量回归通过；日志/提交 SHA |

### 10.5 关键测试设计

**规格更新测试**（对应第 3 项）：

```text
1. 导入 specs/checkout.md v1（规则 A）
2. POST /api/context 问“库存不足能否下单？”
3. 断言 context 包含 v1 文本和 [S1] 引用
4. 修改 specs/checkout.md 为 v2（规则 B），同一 source_key 重新导入
5. 再 POST /api/context
6. 断言 context 包含 v2 文本、不包含 v1 文本
7. 断言 sources.version=2，旧 chunks 不再 is_current
```

**任务恢复测试**（对应第 5 项）：

```text
1. docker compose down -v（空状态）
2. docker compose up -d
3. POST /api/tasks 创建任务，保存目标/规格版本/上下文快照
4. docker compose restart app
5. GET /api/tasks/{id} 返回同一任务
6. POST /api/context 带上 task_id，返回的上下文使用保存的规格版本
```

**红绿测试**（对应第 6 项）：

```text
1. 基线提交：app/checkout.py 中的目标函数 raise NotImplementedError
2. 运行 pytest tests/test_checkout.py → 失败（原因是未实现，不是导入错误）
3. MiniMax Code 修改 app/checkout.py 实现功能
4. 同一测试 → 通过
5. 运行全量 pytest → 全部通过
6. 保存 before/after 日志、diff、会话截图
```

### 10.6 提交前检查

- [ ] 只改 `minimax/`；`git diff --name-only` 没有 `qoder/`、`gaode/`、`dify/`、`stepfun/`、`src/`
- [ ] `minimax/` 有 specs/code/tests 三类来源，且上下文引用可回查
- [ ] 规格 v1→v2 更新后，旧内容不再出现在 context
- [ ] 任务空状态→保存→重启→读取→使用，有日志
- [ ] 目标测试修改前失败、修改后通过、回归通过
- [ ] MiniMax Code 会话/UID/截图/dev record 齐全
- [ ] Docker Compose 在干净卷上从零跑通
- [ ] 无真实 token/key；`.env.example` 只有变量名
- [ ] 目标分支/40 位 SHA 与提交一致

---

## 11. 最终结论

### 11.1 复审判定

**REVISE。**

- 原报告的 **M0 NOT READY** 结论正确；
- 但原报告的 **六项验收矩阵**、**2/6 判定**、**401 阻塞判断**、**PowerContext-on-seekdb 关键决策** 需要修订；
- 原报告漏掉了 **规格更新重导入** 和 **红绿测试** 两个硬验收；
- 没有不可解决的硬阻塞，因此不是 BLOCKED；
- 不能 APPROVE，因为按原报告直接执行会把 M1 带向错误的验收方向。

### 11.2 一句话总结

> 原审计找对了“M0 不通过”的结论，但用错了尺子：它用 Qoder 的提交清单量 MiniMax 的 SDD 六项，把“工具已安装/服务健康”当成“验收部分通过”，又把“外部脚本 401/seekdb 未装”当成硬阻塞。修订验收尺、改用 Scheme B、用 MiniMax Code 实际改码并补上规格更新与红绿测试后，M1 可以开始。

### 11.3 下一步

- 等用户/ChatGPT 确认本复审；
- 确认后，按第 9 节锁定基线、环境和架构决策；
- 进入 M1 时，先建 worktree 和失败测试，不要先写网站/包装材料；
- 在用户明确批准前，不开始开发、不安装、不启动/停止服务、不提交。

---

## 附录 A：关键证据命令与结果

### A.1 Git

```text
git status --short --branch
## ecosystem/gaode-skill-remediation
?? MINIMAX_M0_AUDIT_REPORT.md

git rev-parse 2026-competition-ecosystem origin/2026-competition-ecosystem upstream/2026-competition-ecosystem
d647275c308e09b7b623f322a26f5c4e85734fb0
52f5f60f08cf7eeda54abcb63cd60d0ca14a2816
d647275c308e09b7b623f322a26f5c4e85734fb0

git log --oneline d647275c..origin/2026-competition-ecosystem
52f5f60f docs(qoder): 回填 qoder 资产提交号
31c54099 docs(qoder): 更新运行说明与实测口径，刷新站点截图
b26bb78c feat(qoder): 溯源 SourceTrail — seekdb 混合检索 + PowerContext 长期记忆

git diff --stat d647275c..origin/2026-competition-ecosystem
50 files changed, 6520 insertions(+)

git ls-tree -r --name-only HEAD -- minimax/
minimax/.gitkeep

git ls-tree -r --name-only origin/2026-competition-ecosystem -- minimax/
minimax/.gitkeep

git log --all --oneline -- minimax/
d647275c chore: initialize 2026 competition ecosystem directories
```

所有本地/远端 ref 的 `minimax/` 均只有 `.gitkeep`；没有其他 minimax 文件。

### A.2 VM

```text
free -m
total 7894; used 5413; free 233; buff/cache 2246; available 2155
swap 3897 total; 2309 used

df -h /
/dev/sda3 59G 43G 13G 78% /

nproc
4

python3 --version
Python 3.10.12
command -v python3.12 -> none
command -v uv -> none
command -v pip3 -> none

docker --version
Docker version 29.7.2, build a7dcaa6
docker compose version
Docker Compose version v5.5.0

docker ps -q | wc -l
27

docker stats --no-stream (关键行)
ollama          3.349GiB / 7.709GiB   43.44%
dify-api-1      779.6MiB / 7.709GiB    9.88%
powercontext     64.57MiB / 7.709GiB    0.82%
```

PowerContext：

```text
/health/ready -> 200
image powercontext:1.4.0
state running / healthy / RestartCount 0
Python 3.11.18
pylibseekdb -> None
DATABASE_KIND=sqlite
ACCESS_MODE=enforced
```

seekdb：

```text
no seekdb process
no listener on 2881/2882
```

### A.3 Windows

```text
TotalGB=23.8 FreeGB=10.6
C: FreeGB=52.9
D: FreeGB=48.3
Python 3.12.9
pip 26.1.2
pylibseekdb -> None
docker -> not found
```

### A.4 PyPI

```text
pylibseekdb latest=1.4.0.post2
requires_python=>=3.11
pylibseekdb-1.4.0.post2-cp312-abi3-win_amd64.whl  62.9 MB
pylibseekdb-1.4.0.post2-cp312-abi3-manylinux_2_28_x86_64.whl  51.5 MB

powercontext 1.4.0 seekdb extra:
pylibseekdb<2,>=1.4.0.post1; (sys_platform == "linux" or sys_platform == "darwin") and extra == "seekdb"
```

这说明：

- `pylibseekdb` 有 Windows wheel，Python 3.11+；
- PowerContext 的 `[seekdb]` extra 在 Windows 上不会安装 `pylibseekdb`，所以方案 A 在 Windows 不可行；
- 方案 B 直接使用 `pylibseekdb`，Windows 可行。

### A.5 MiniMax Code

```text
worker/agent.md tools:
read, write, edit, bash, task_query, task_output, task_stop,
grep, glob, todowrite, web_fetch, website_deploy

config.yaml:
permissionMode: bypassPermissions
models: MiniMax-M3, MiniMax-M3.1-Flash
default: minimax/MiniMax-M3.1-Flash

历史会话 llm-call.json:
model = "MiniMax-M3.1-Flash"
provider = "minimax"
```

外部脚本：

```text
llm_call.py -> Error 401: {"code":401,"message":"token is required"}
```

结论：401 只影响独立脚本，不影响 MiniMax Code worker 的代码修改能力。

### A.6 Qoder 关键代码

```text
qoder/app/ingest.py: ingest_text()
  - content_hash = sha256(clean)
  - SELECT * FROM documents WHERE content_hash = %s
  - 存在则返回 duplicate
  - 不存在则 doc_id = _doc_id(title, content_hash)，INSERT 新文档/chunks
  - 没有按 title/source_key 替换旧文档

qoder/app/db.py:
  - pylibseekdb.open(path)
  - autocommit=True
  - FULLTEXT ngram + VECTOR(1024) + HNSW

qoder/deploy/docker-compose.yml:
  - app: python:3.12-slim + pylibseekdb
  - powercontext: SQLite
  - 两个容器 + 两个 volume
```

这证明 Scheme B 可行，但也证明 Qoder 的默认更新不是“替换旧版本”。

---

## 附录 B：原报告需修订的具体位置

| 原报告位置 | 需要怎么改 |
|---|---|
| 第 7.1 节 | 删除“官方原文缺失/按 Qoder 重构”的整段，替换为本轮官方六项原文 |
| 第 7.2 节矩阵 | 六项改为能跑/MiniMax/上下文/数据库/状态/改码；判定改为 0 PASS / 6 FAIL |
| 第 7.3 节 | 按官方六项重写逐项解释，补规格更新和红绿测试 |
| 第 6.3/6.5 节 | 说明 401 只影响外部脚本；MiniMax Code 可改码；官方第 2 项不要求运行时调用模型，验收层面不需要运行时 API key |
| 第 9.1 节 | 把 Scheme B 改为默认主路线；Scheme A 仅在官方明确要求 PowerContext-on-seekdb 时启用 |
| 第 9.4 节 | 把“记忆跨会话/检索/任务中断/失败记录”改为官方六项对应的验证，尤其规格更新和红绿测试 |
| 第 9.3 节 | 增加 specs/code/tests 样例、`test_spec_update.py`、`test_task_restart.py`、`test_checkout.py`；网站/截图后置 |
| 第 8 节 | 把 VM 风险归因改为 Ollama 3.35 GB；说明停 Ollama 或改用 Windows 的条件性方案 |
| 第 5 节 | 不要把 TaskOutcome 当 live task；增加 `tasks`/`task_events` 设计 |
| 第 11 节 | 保留 M0 NOT READY，但把“没有运行时闭环”改成“没有 SDD 产物和六项证据” |

---

## 附录 C：审查限制

- 本轮没有执行 `docker compose up`、没有启动 MiniMax Code、没有运行 pytest，因此第 1/2/3/5/6 项都是“当前证据不足”，不是“已验证失败”。
- 第 4 项是“当前没有 seekdb/OceanBase 实例”，属于事实性 FAIL；但安装可行，不是硬阻塞。
- VM 资源是动态值，可能随其他容器变化；本复审只记录 2026-10-31 的快照。
- 没有读取 MiniMax 凭据、PowerContext token 或任何密钥；没有把敏感内容写入本报告。
- 没有修改原报告；本复审是独立文件，供用户/ChatGPT 对照审阅。