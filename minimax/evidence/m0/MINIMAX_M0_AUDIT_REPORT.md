# OceanBase 2026 生态创新赛道 · MiniMax 赛题 M0 调查报告

> **结论先行：M0 不通过（NOT READY）。**
>
> 当前 `minimax/` 资产目录只有一个 0 字节的 `.gitkeep`，没有任何可评审交付物；当前工作区不在目标分支 `2026-competition-ecosystem` 上；VMware Ubuntu 虚拟机内没有可用的 seekdb；当前可用的 MiniMax 模型入口是 MiniMax Code 客户端，外部脚本直连模型网关返回 401；PowerContext 1.4.0 服务本身真实可用且具备任务状态持久化设计，但尚无任何 MiniMax 资产接入它。
>
> 六项验收口径下：**0 项通过、2 项部分通过、4 项不通过**。环境在补齐运行时和资产后“可以完成”，但当前状态不能直接进入提交。

- 调查时间：2026-10-30 22:00–22:30（Asia/Shanghai）
- 调查对象：`D:\OceanBase-2026\powercontext-ecosystem`、VMware Ubuntu 22.04 虚拟机 `192.168.253.128`
- 目标分支：`2026-competition-ecosystem`
- 目标资产目录：`minimax/`
- 报告性质：**只读技术调查**，不是实现、安装、部署或验收执行记录

---

## 0. 一页结论

| 维度 | 结论 | 判定 |
|---|---|---|
| Git 工作区 | 当前 worktree 在 `ecosystem/gaode-skill-remediation`；目标分支被另一个 worktree 占用；本地目标分支落后 `origin` 3 个提交 | **BLOCKED** |
| `minimax/` 资产 | 所有 ref 均只有 `minimax/.gitkeep`（0 字节），无历史、无未跟踪文件、无隐藏分支 | **BLOCKED** |
| VMware Ubuntu 中的 SeekDB | 未安装二进制、未安装 `pylibseekdb`、无 2881/2882 监听、无 Python 3.11+ | **BLOCKED（当前）** |
| PowerContext 1.4.0 | 容器真实运行且健康；113 条 OpenAPI 路径；Task Outcome 与后台处理持久化设计成立 | **PARTIAL（服务就绪，未接入）** |
| MiniMax 模型 | MiniMax Code 已安装、已登录、已配置 M3/M3.1-Flash；外部直接调用 401 | **PARTIAL** |
| 六项官方必做验收 | 0 通过 / 2 部分通过 / 4 不通过 | **NOT READY** |

### 0.1 三个必须先确认的问题

在进入 M1 前，请 ChatGPT/用户确认：

1. **官方 MiniMax 题面的六项必做验收原文是什么？** 本报告在仓库、分支、worktree、本地任务书和公开网络中都没有找到 MiniMax 题面原文；第七节按同赛道 Qoder 提交清单重构了口径，不能替代官方原文。
2. **目标 SHA 用哪一个？** 本地 `2026-competition-ecosystem` 是 `d647275c`；`origin/2026-competition-ecosystem` 是 `52f5f60f`（含 Qoder 资产，领先 3 个提交）。平台按 40 位 SHA 锁定评测快照，必须明确用哪个。
3. **seekdb 的官方要求是“独立业务库”还是“PowerContext 必须跑在 seekdb 后端”？** 前者可用 Qoder 文档声明支持的 Windows 嵌入式方案；后者必须选 Linux VM 路线，且当前 VM 需要先装 Python 3.11+ 和 `pylibseekdb`。

---

## 1. 调查边界与只读声明

本次调查遵守了以下约束：

- **除本报告外未修改任何文件**；`MINIMAX_M0_AUDIT_REPORT.md` 是唯一新增文件。
- **未安装依赖**：没有安装 seekdb、`pylibseekdb`、PowerContext、Python 3.11/3.12、任何 pip/npm 包。
- **未启动或停止服务**：没有重启 `powercontext` 容器，没有操作 Dify、Ollama、Docker Compose。
- **未切换分支**、未 commit、未 push、未提交评测。
- **未打印或落盘真实密钥值**：只确认了环境变量名、配置文件键名和凭据文件是否存在；没有打印 token、API key、`.credentials.yaml` 内容。
- **未触碰其他已取得成绩的赛题 worktree**；仅对其做了只读 `git status`/`git log` 查询。
- **未执行六项验收**：当前环境不具备执行条件，避免把“未执行”写成“通过”。

两处需要如实说明的只读探测：

1. 对运行中的 PowerContext SQLite 做了**只读行数统计**（`mode=ro`），没有写入、没有导出内容。
2. 用 MiniMax Code 的本地 `llm-call` 脚本做了一次**最小鉴权探测**，返回 401；没有产生可用模型调用，也没有输出凭据。

---

## 2. Git 分支、HEAD、远端与 worktree

### 2.1 仓库结构

这是一个 **多 worktree 仓库**：主仓库的 `.git` 在 `D:\OceanBase-2026\powercontext\.git`，当前目录 `D:\OceanBase-2026\powercontext-ecosystem` 只是它的一个 linked worktree。

| 项目 | 实际值 | 证据 |
|---|---|---|
| 当前 worktree | `D:/OceanBase-2026/powercontext-ecosystem` | `git rev-parse --git-dir` → `D:/OceanBase-2026/powercontext/.git/worktrees/powercontext-ecosystem` |
| 公共 git 目录 | `D:/OceanBase-2026/powercontext/.git` | `git rev-parse --git-common-dir` |
| 当前分支 | `ecosystem/gaode-skill-remediation` | `git worktree list --porcelain` |
| 当前 HEAD | `49c0c034d08de86f40e4598beaf622c5f5a114b1` | `git log -1` |
| HEAD 提交时间 | 2026-10-30 13:18:58 +0800 | 同上 |
| HEAD 提交说明 | `feat(gaode): complete second-round remediation` | 同上 |
| 工作区状态 | 干净（本报告写入前） | `git status --porcelain=v1` 无输出 |
| 当前分支 upstream | **未配置** | `git rev-parse @{u}` → `fatal: no upstream configured` |

### 2.2 目标分支的真实位置

| 引用 | SHA | 说明 |
|---|---|---|
| 本地 `2026-competition-ecosystem` | `d647275c308e09b7b623f322a26f5c4e85734fb0` | 提交说明 `chore: initialize 2026 competition ecosystem directories` |
| `upstream/2026-competition-ecosystem` | `d647275c308e09b7b623f322a26f5c4e85734fb0` | 与本地目标分支相同 |
| `origin/2026-competition-ecosystem` | `52f5f60f08cf7eeda54abcb63cd60d0ca14a2816` | 提交说明 `docs(qoder): 回填 qoder 资产提交号`，领先本地 3 个提交 |

远端与跟踪关系：

| remote | URL | 说明 |
|---|---|---|
| `origin` | `https://github.com/xkr66607/oceanbase-2026-powercontext.git` | 个人提交仓；`origin/2026-competition-ecosystem` 领先本地 3 个提交 |
| `upstream` | `https://github.com/oceanbase/powercontext.git` | 官方上游；本地目标分支跟踪 `upstream/2026-competition-ecosystem` |

`origin` 领先的 3 个提交：

- `52f5f60f` — `docs(qoder): 回填 qoder 资产提交号`
- `31c54099` — Qoder 运行说明
- `b26bb78c` — `feat(qoder): 溯源 SourceTrail`（Qoder 资产主体）

**关键事实：目标分支不在当前目录，而在 `D:/OceanBase-2026/powercontext`。**

`git worktree list --porcelain` 显示：

```
worktree D:/OceanBase-2026/powercontext
HEAD d647275c308e09b7b623f322a26f5c4e85734fb0
branch refs/heads/2026-competition-ecosystem
```

而当前 worktree 是：

```
worktree D:/OceanBase-2026/powercontext-ecosystem
HEAD 49c0c034d08de86f40e4598beaf622c5f5a114b1
branch refs/heads/ecosystem/gaode-skill-remediation
```

### 2.3 目标 worktree 不是干净起点

`D:\OceanBase-2026\powercontext` 当前有未跟踪文件：

```
## 2026-competition-ecosystem...upstream/2026-competition-ecosystem
?? DIFY_HANDOVER_AUDIT.md
?? M0_ENVIRONMENT_REPORT.md
?? dify/.env.example
?? dify/DEPENDENCIES.md
?? dify/README.md
?? dify/dsl/
?? dify/evidence/
?? dify/examples/
```

这些是 Dify 赛题的交付物/证据，**不能清理、不能覆盖、不能混入 MiniMax 提交**。因此不建议直接在 `D:\OceanBase-2026\powercontext` 上开发 MiniMax。

### 2.4 当前分支与目标分支的关系

- `git merge-base --is-ancestor 2026-competition-ecosystem HEAD` 返回 0：目标分支的初始化提交是当前 HEAD 的祖先。
- `git diff --stat 2026-competition-ecosystem..HEAD` 只显示 `gaode/` 下的 17 个文件、3689 行新增，没有 `minimax/` 改动。

这说明当前分支是“Qoder 初始化提交 + Gaode 资产”的 Gaode 工作区，不是 MiniMax 工作区。若直接在当前目录提交 MiniMax，提交会落到 `ecosystem/gaode-skill-remediation`，与目标分支不符。

### 2.5 结论与建议

**M0 判定：BLOCKED。**

M1 应新建专用 worktree，例如：

```powershell
git -C D:\OceanBase-2026\powercontext worktree add `
  D:\OceanBase-2026\powercontext-minimax `
  -b ecosystem/minimax-<slug> `
  origin/2026-competition-ecosystem
```

不要复用当前 Gaode worktree，也不要在带未跟踪 Dify 文件的 `D:\OceanBase-2026\powercontext` 上直接开发。基线建议用 `origin/2026-competition-ecosystem`（`52f5f60f`），以保留 Qoder 资产并拿到最新提交；若平台要求本地目标 SHA，则先确认 `d647275c` 与 `52f5f60f` 哪个是评测快照。

---

## 3. `minimax/` 目录现状

### 3.1 实际内容

| 查询 | 结果 |
|---|---|
| `git ls-tree -r --name-only HEAD -- minimax/` | `minimax/.gitkeep` |
| `git ls-tree -r --name-only 2026-competition-ecosystem -- minimax/` | `minimax/.gitkeep` |
| `git ls-tree -r --name-only origin/2026-competition-ecosystem -- minimax/` | `minimax/.gitkeep` |
| `.gitkeep` 大小 | 0 字节（空 blob `e69de29b...`） |
| `git status --porcelain -- minimax/` | 无输出（无未跟踪文件） |
| `git log --all --oneline -- minimax/` | 只有 `d647275c chore: initialize 2026 competition ecosystem directories` |
| 含 `minimax` 的分支/ref | 无 |
| 不可达提交触碰 `minimax/` | 无（`git fsck` 未发现） |

### 3.2 结论

**M0 判定：BLOCKED（资产不存在）。**

这不是“资产有缺陷、验收未通过”，而是“**没有任何可评审资产**”。与之前 Dify 赛题“未通过 = 无可评估产物”的性质相同。当前 `minimax/` 连 README、运行说明、示例数据、验证样例都没有，无法进入任何验收。

---

## 4. VMware Ubuntu 虚拟机中的 SeekDB 实际可用性

### 4.1 虚拟机基线

| 项目 | 实际值 |
|---|---|
| 系统 | Ubuntu 22.04.5 LTS |
| 内核 | `6.8.0-138-generic` |
| 主机名 | `xkr-virtual-machine` |
| vCPU | 4 |
| 内存 | 7.7 GiB 总量；约 5.5 GiB 已用；约 1.8 GiB 可用 |
| Swap | 3.8 GiB 总量；约 1.9 GiB 已用 |
| 根分区 | 59 GB 总量；43 GB 已用；约 13 GB 可用（78%） |
| 容器运行时 | Docker Engine 29.7.2；Compose v5.5.0；buildx v0.36.1 |
| 运行中容器 | 约 27 个（Dify 1.17.1 栈、PowerContext 1.4.0、Ollama 等） |
| glibc | 2.35 |
| SSH | `xkr@192.168.253.128`，密钥登录可用 |

### 4.2 当前是否可用：不可用

| 检查项 | 结果 | 证据 |
|---|---|---|
| `seekdb` 二进制 | 不存在 | `command -v seekdb` 无输出 |
| `obd` / `obclient` | 不存在 | `command -v` 无输出 |
| 2881/2882 端口 | 无监听 | `ss -ltnp` 中没有 OceanBase/seekdb 端口 |
| `pylibseekdb` | 未安装 | `python3 -c "import pylibseekdb"` 失败；pip 包列表无 |
| Python 3.11+ | 未安装 | `python3 --version` → 3.10.12 |
| pip / uv | 未安装 | `command -v pip/pip3/uv` 均无 |
| MySQL 客户端 | 有 | `mysql` 8.0.46（只能作为客户端，不能证明服务端存在） |
| Docker 镜像 | 无 seekdb | `docker images` 无 seekdb 镜像 |
| 文件系统 | 无 seekdb 文件 | `/home/xkr /opt /usr/local` 下未发现 |

### 4.3 是否“可安装”：可以，但有明确前提

PyPI 元数据（2026-10-30 查询）：

- 包名：`pylibseekdb`
- 最新版：`1.4.0.post2`
- `requires_python`：`>=3.11`
- Linux x86_64 wheel：`pylibseekdb-1.4.0.post2-cp311-cp311-manylinux_2_28_x86_64.whl`，约 **54 MB**
- Windows wheel：`pylibseekdb-1.4.0.post2-cp312-abi3-win_amd64.whl`，约 **66 MB**
- Ubuntu 22.04 的 glibc 2.35 ≥ manylinux_2_28 要求的 2.28，Linux wheel 兼容

但当前 VM 有三道坎：

1. **Python 版本不够**：只有 3.10.12；`apt-cache policy python3.11` 只给出 `3.11.0~rc1-1~22.04.1`（RC 版本，不适合作为交付基线），`python3.12` 没有候选。需要 `uv`/独立 CPython 或自定义 Docker 镜像。
2. **没有 `pylibseekdb`**：即使 Python 版本够，也要联网安装 54 MB wheel。
3. **PowerContext 的 seekdb 后端未安装**：容器内 Python 3.11.18，但没有 `pylibseekdb`；`powercontext:1.4.0` 镜像没有 `[seekdb]` extra。镜像里 `/usr/local/bin/pip` 存在，但它指向系统 Python 3.11，而 PowerContext 跑在 `/app/.venv`，该 venv 没有 pip 模块（`python -m pip` 报 `No module named pip`），所以不能靠现成 pip 一步装进运行环境。要切换 `DATABASE_KIND=seekdb`，需要重建镜像或在 venv 内显式安装。

### 4.4 PowerContext 对 seekdb 的原生支持

PowerContext 1.4.0 的配置文档明确支持三种后端：

> `POWERCONTEXT_SERVER_DATABASE_KIND`：`sqlite`、`seekdb` 或 `oceanbase`
>
> 来源：`docs/zh/docs/operate/configuration.md:101`

`pyproject.toml` 的 `seekdb` extra：

```toml
seekdb = [
    "pylibseekdb>=1.4.0.post1,<2; sys_platform == 'linux' or sys_platform == 'darwin'",
]
```

**注意：** 该 extra 的 platform marker 只覆盖 Linux/macOS，不覆盖 Windows。也就是说：

- Linux VM 上可以让 PowerContext 直接跑在 seekdb 后端；
- Windows 上不能通过 PowerContext 的 `[seekdb]` extra 走 seekdb 后端；
- Windows 仍可**单独**安装 `pylibseekdb`，把它当作业务数据库使用。

文档同时说明：SQLite 与嵌入式 seekdb 只支持单进程 `all` 角色；OceanBase 才支持 `api` / `background` 拆分。

### 4.5 同赛道 Qoder 的 Windows 路径（文档/代码级先例）

`origin/2026-competition-ecosystem:qoder/` 是同一分支上的既有资产，可以作为工程先例：

- 技术栈：Python 3.12 / FastAPI / seekdb 1.4（嵌入式 `pylibseekdb`）/ PowerContext 1.4.1 / 原生 JS
- 运行说明明确写：**Windows 10/11、Ubuntu 22.04+、macOS 13+ 均可**；Python 3.12（3.13 也已验证）
- `requirements.txt` 包含 `pylibseekdb>=1.4.0,<2.0`
- `qoder/app/db.py` 在 embedded 模式下 `pylibseekdb.open(path)`，用 MySQL 协议访问
- 业务库使用 seekdb 的 `VECTOR(1024)` + HNSW + ngram FULLTEXT；PowerContext 仍用 SQLite 持久化记忆
- Qoder runbook 还给出 `SEEKDB_MODE=server` 回退，默认 2881

这说明：**“seekdb 真实可用”不一定要求 VM；Qoder 资产把 Windows + Python 3.12 + `pylibseekdb` 嵌入式模式写进了依赖和运行说明。** 但本次没有复跑 Qoder 的 Windows 启动，因此这是文档/代码级先例，不是本机实测结论。Qoder 资产本身仍有“UID/截图待补、网站待发布”的未完成项，也不能把它的“已提交”误读为“官方已验收通过”。

### 4.6 VM 资源风险

VM 当前只有约 **1.8 GiB 可用内存**，却跑着 27 个容器（含 4 个 `dify-api`、plugin-daemon、nginx、Ollama、PowerContext）。如果再安装 Python 3.12 + `pylibseekdb` + 构建镜像，存在 OOM 和磁盘压力：

- 13 GB 可用磁盘，构建 Python 镜像 + 54 MB wheel + seekdb 数据目录，空间够但不宽裕；
- 1.8 GiB 可用内存，叠加 seekdb 与 PowerContext 后风险较高；
- 若走 VM 路线，M1 需要先决定停掉/限制 Dify 栈（这会触碰已有赛题服务，必须另行批准）。

### 4.7 结论

**M0 判定：BLOCKED（VM 内当前不可用）。**

- 若官方要求“在提供的 VMware Ubuntu 内使用 seekdb”：当前不可用，M1 必须先装 Python 3.11+ 与 `pylibseekdb`，并处理资源问题。
- 若官方只要求“项目真实使用 seekdb”：Windows 嵌入式路径可行，且有 Qoder 文档/代码级先例，风险更低。

---

## 5. PowerContext 1.4.0 的真实接口与任务状态持久化能力

### 5.1 运行实例

| 项目 | 实际值 |
|---|---|
| 容器 | `powercontext`，镜像 `powercontext:1.4.0` |
| 镜像构建时间 | 2026-10-30 21:02:31 +08:00 |
| 镜像大小 | 150,895,607 字节（约 144 MB） |
| 容器状态 | `running`，`healthy`，`RestartCount=0` |
| 端口 | `127.0.0.1:18000 -> 8000`（仅 VM 回环） |
| 数据卷 | `powercontext_data:/data` |
| 数据文件 | `powercontext.db` 约 868 KB；`-wal` 约 4 MB；`-shm` 32 KB |
| 数据库后端 | `POWERCONTEXT_SERVER_DATABASE_KIND=sqlite` |
| 版本 | `powercontext --version` → `1.4.0` |
| 容器内 Python | 3.11.18 |
| 容器内 `pylibseekdb` | **未安装** |
| 容器内 pip | `/usr/local/bin/pip` 存在，但指向系统 Python 3.11；`/app/.venv` 没有 pip 模块，不能直接给 PowerContext venv 安装包 |
| 认证模式 | `POWERCONTEXT_SERVER_ACCESS_MODE=enforced` |
| 非回环免认证 | `POWERCONTEXT_SERVER_ALLOW_UNAUTHENTICATED_NON_LOOPBACK=true`（但只发布在回环地址） |
| 认证 token | `POWERCONTEXT_SERVER_AUTH_TOKEN` 存在（只确认变量名，未读取值） |

### 5.2 真实接口面

镜像内 OpenAPI（tag `powercontext-v1.4.0`）：

- `/v1/` 下 **111 条路径**
- 加 `/health/live`、`/health/ready` 共 **113 条路径**

核心路径与用途：

| 路径 | 用途 | 备注 |
|---|---|---|
| `POST /v1/memory/remember` | 写入 Atomic Memory | legacy remember 输入，创建独立 Atomic Memory 与 Owner |
| `POST /v1/context/prepare` | 为 Agent 回合准备有界上下文 | 返回临时上下文，不持久化、不注入 |
| `POST /v1/work/outcomes/record` | 记录一次 Task Outcome | 完成/中断边界；带 status、checks、evidence |
| `POST /v1/sources/working-notes` | 捕获会话内工作笔记 | 短期 Source 证据，不自动生成 Artifact |
| `POST /v1/sources/content` | 捕获内容 Source | 进入 Source Journal，供后台处理 |
| `POST /v1/handoff/*` | 跨会话交接 | prepare/acknowledge/continue |
| `/v1/atomic-memory/*` | 记忆列表、检索、修订 | 读写记忆 |
| `/v1/scopes/*` | Scope 管理 | 会话/项目隔离 |
| `/v1/skill/*` | Skill 注册与发布 | 可选 |
| `/v1/experience/*` | Experience 孵化 | 可选 |
| `/v1/candidates/*` | 候选审核 | 可选 |

认证是真实生效的：

- `GET /health/ready` → 200
- 不带 token 的 `GET /openapi.json` → 401
- 容器环境存在 `POWERCONTEXT_SERVER_AUTH_TOKEN`

因此，任何接入方都必须通过 `Authorization: Bearer <token>` 访问；token 只能运行时注入，不能入库、不能提交。

### 5.3 任务状态持久化的真实能力

这是本次调查最关键的技术结论之一：**PowerContext 不是“任务管理器”，但它提供了可持久化的任务结果与后台处理状态。**

#### （1）Task Outcome：完成/中断边界的持久记录

`POST /v1/work/outcomes/record` 的请求体：

```json
{
  "scope_id": "...",
  "source_id": "...",
  "outcome": {
    "schema": "powercontext.task-outcome.v1",
    "trust": "untrusted_observation",
    "objective": "...",
    "status": "succeeded | partial | blocked | failed | cancelled | unknown",
    "summary": "...",
    "handoff_receipt_ref": null,
    "observations": [...],
    "checks": [
      {
        "name": "...",
        "status": "passed | failed | skipped | timed_out | unavailable | cancelled | unknown",
        "basis": "...",
        "evidence": [...]
      }
    ],
    "produced_artifacts": [...],
    "remaining_work": ["..."]
  }
}
```

接口描述明确写道：

> “Preserve one attempt's status and checks ... Record observed results at a real completion or interruption boundary. ... An ordinary turn ending does not mean the task is complete.”

这意味着：

- 它适合记录“这一轮尝试的结果/失败原因/未完成项”；
- 它**不适合**当作“实时任务列表”或“任务队列”；
- `remaining_work` 可以成为下一次恢复的输入，但恢复逻辑要由资产自己实现。

#### （2）Working Notes：会话内中间状态

`POST /v1/sources/working-notes` 用于捕获：

- 已检查的文件
- 被放弃的方案
- 验证结果
- 未解决的问题
- 宿主上下文

它是短期 Source 证据，**不会自动生成 Artifact**，只能通过精确引用支持 Handoff。适合“任务进行中”的临时状态，但不是 durable task record。

#### （3）后台处理状态：真正的持久化脏集/租约/意图

`src/powercontext/builtin/persistence/tables.py` 中与处理相关的表：

| 表 | 作用 |
|---|---|
| `pc_sources` | Source 主表 |
| `pc_source_journal_heads` | Source Journal 水位 |
| `pc_source_cursors` | Source 处理游标 |
| `pc_artifacts` / `pc_artifact_heads` | Artifact 与版本头 |
| `pc_artifact_processing_pending` | 每个 binding/scope 的 dirty 水位与 flush generation |
| `pc_artifact_processing_auto_wave_targets` | 自动波次目标（wave_id、完成标记） |
| `pc_artifact_processing_leases` | Supervisor 租约（holder、generation、过期时间） |
| `pc_artifact_processing_binding_states` | 每个 binding 的最小检查状态 |
| `pc_artifact_processing_sequences` | 单调递增的 pending sequence |
| `pc_artifact_processing_intents` | 已接受的调用意图 |
| `pc_artifact_processing_schema` | 处理 schema 版本/迁移阶段 |
| `pc_topic_memory_*` | Topic Memory 工作预算、修订发布、检索形状 |

RFC 1515 的关键设计：

- “Source 写入与长处理解耦，显式请求先持久化意图再返回”
- “已接受的调用意图持久化，业务进度由处理器持久化；恢复不需要 Job 历史或阶段 checkpoint”
- “SQLite 使用单进程任期，OceanBase 使用 Lease、Leader 和 fencing”
- “旧任期 Worker 的业务提交必须整体失败，新任期从持久化事实恢复”
- “退避留在 Supervisor 内存，不建立持久化 Job、运行历史或阶段 checkpoint”

这解释了一个容易误判的点：**PowerContext 的“任务状态”不是一张 `tasks` 表，而是“Source/Artifact + 处理水位 + 租约 + Task Outcome”的组合。** 资产若需要“多步任务断点续跑”，必须自己维护任务状态机，并把关键结果写入 PowerContext 的 Task Outcome / Memory / Working Notes。

#### （4）实际数据证据

对 `/data/powercontext.db` 做只读统计（`mode=ro`）：

- 86 张表
- `pc_scopes`：1
- `pc_sources`：35
- `pc_artifacts`：35
- `pc_artifact_heads`：35
- `pc_atomic_memory_current`：35
- `pc_artifact_processing_intents`：4
- `pc_source_journal_heads`：1
- `pc_access_audit`：450
- WAL 文件约 4 MB

说明该实例已经被真实使用过（Dify 集成），不是空库；后台处理意图与记忆均有持久化数据。

#### （5）未验证项

**没有做重启持久化测试。** 因为要求“不启动或停止服务”，重启 `powercontext` 会违反约束。因此：

- “SQLite WAL + 持久化表 + RFC 设计”成立；
- “重启后数据仍在”目前是**代码/文档级证据**，不是本次实测结论；
- M1 必须补一次“写入 → 重启 → 读取”的验收，才能把它写成 PASS。

### 5.4 结论

**M0 判定：PARTIAL。**

- 服务真实、认证真实、持久化设计真实；接口清单来自同版本 tag，live `/openapi.json` 401 证明路由存在，但未做带 token 的接口实测；
- 运行实例是 SQLite，不是 seekdb；
- 没有任何 MiniMax 资产接入；
- 重启持久化未实测；
- 端口只绑 VM 回环，Windows 侧应用不能直接访问，需要 SSH 隧道或把应用放到 VM。

---

## 6. MiniMax 模型的实际调用与代码修改条件

### 6.1 MiniMax Code 安装与登录状态

| 项目 | 实际值 |
|---|---|
| 安装目录 | `D:\MiniMax Code`（`resources\app.asar` 约 353 MB） |
| 应用数据 | `C:\Users\谢开然\.minimax` |
| 登录凭据 | `~/.minimax/auth/prod` 存在（未读取内容） |
| 配置 | `~/.minimax/config.yaml` |
| Provider | `minimax`，名称 `MiniMax` |
| SDK 协议 | `@ai-sdk/anthropic` → `messages` |
| 网关 | `https://agent.minimax.cn/mavis/api/v1/llm/v1` |
| 模型 | `MiniMax-M3`、`MiniMax-M3.1-Flash`（`model_order` 还列出 M2.7 / M2.7-highspeed） |
| 默认模型 | `minimax/MiniMax-M3.1-Flash` |
| 上下文窗口 | 512,000；可选 1,000,000 |
| 思考配置 | `defaultModelThinking.effort: xhigh`，`variant: thinking` |
| 当前进程 | **未运行**（`Get-Process` 无 MiniMax 进程） |

### 6.2 模型路由验证

用 Python 3.12（已安装 `httpx` + `pyyaml`）运行 MiniMax Code 的 `llm_call.py --list`：

```
minimax/MiniMax-M3  —  M3
minimax/MiniMax-M3.1-Flash  —  M3.1-Flash (default)
```

说明：

- 配置文件可解析；
- 模型路由存在；
- `llm-call` 脚本的依赖在 Python 3.12 下满足；
- Python 3.13.3（系统默认）没有 `httpx`，直接跑会 `ModuleNotFoundError`。

### 6.3 真实调用探测：401

执行最小调用：

```powershell
python llm_call.py --config ~/.minimax/config.yaml `
  --model minimax/MiniMax-M3.1-Flash `
  --max-tokens 16 --temperature 0 --timeout 90 `
  --prompt "只回复两个字符：OK"
```

返回：

```json
{"code":401,"message":"token is required"}
```

结论：

- 模型网关可达（网络层 401，不是超时/404）；
- 但外部进程没有可用的 bearer token；
- `config.yaml` 里的 `apiKey` 更像是 MiniMax Code 应用管理的凭据/占位；401 表明普通脚本不能直接拿它当公开 API key 用；
- Windows 和 VM 环境中都未发现 `MINIMAX_API_KEY` 之类的公开平台密钥；
- 因此 **资产运行时直接调用 MiniMax 模型当前不可行**。

可行的替代路径只有两条：

1. **MiniMax Code 代理调用**：由已登录的 MiniMax Code 客户端/Agent 发起模型调用（开发期可用；运行期要求客户端在运行）。
2. **申请 MiniMax 开放平台 API key**：通过官方平台获取后以环境变量注入；当前环境中未发现。

### 6.4 代码修改条件

如果进入 M1，代码修改的边界和前提是：

| 条件 | 要求 |
|---|---|
| 修改范围 | 只改 `minimax/`；不改 PowerContext `src/`、不改其他赛题目录 |
| Python 版本 | 建议 3.12（Windows 已有 3.12.9；`pylibseekdb` 有 cp312-abi3 wheel） |
| 依赖 | `pylibseekdb`（Windows/Linux）、FastAPI/uvicorn 或纯静态前端；依赖通过 requirements 声明，不把依赖产物或数据库二进制提交进仓库 |
| PowerContext | 通过 REST API 接入；token 从环境变量注入，禁止入库/入日志 |
| 模型调用 | 默认离线/确定性逻辑；若要真实模型调用，需 MiniMax Code 代理或平台 API key |
| 数据 | seekdb 数据目录放 `minimax/data/` 并 gitignore；示例数据放 `minimax/sample-data/` |
| 密钥 | 只提交 `.env.example`；不提交 `.env`、token、key |
| 端口 | PowerContext 在 VM 回环 18000；Windows 应用需 SSH 隧道，或把应用放 VM |
| 提交 | 只提交 `minimax/` 资产；目标分支 + 40 位 SHA；不混入 Gaode/Dify 文件 |

### 6.5 结论

**M0 判定：PARTIAL。**

- MiniMax Code 作为“开发工具”可用：已安装、已登录、模型已配置；
- MiniMax 模型作为“资产运行时依赖”当前不可用：外部调用 401，未发现公开 key；
- 代码修改本身没有技术障碍，障碍在运行时凭据与运行位置。

---

## 7. 六项官方必做验收：可核验口径与判定

### 7.1 口径来源与不确定性

**没有找到 MiniMax 官方题面原文。** 已检索：

- 仓库全部分支/提交/工作树
- `minimax/` 历史（只有初始化提交）
- `D:\OceanBase-2026\wsl-tmp\NEXT_TASKS_INDEX.md` 及任务书
- 公开网络检索（未找到 MiniMax 赛题页面）
- 本地 MiniMax Code 配置/技能（未包含赛题原文）

因此，下面六项**不是对官方原文的复述**，而是按同一 `2026-competition-ecosystem` 分支上的 Qoder 赛道既有提交清单（`qoder/SUBMISSION.md`：源码、示例数据、运行说明、4 组验证样例、架构、开发记录、网站、截图、提交检查）以及用户本次要求的六个调查维度重构出的“可执行验收口径”。

**如果 ChatGPT 持有官方六项原文，请直接替换本节逐条判定。**

### 7.2 六项矩阵

| # | 验收项（重构口径） | 需要的证据 | 当前现状 | 判定 |
|---|---|---|---|---|
| 1 | **资产与源码**：`minimax/` 下有可运行项目、README/运行说明、示例数据 | 目录树、启动命令、示例数据、干净克隆可跑 | `minimax/` 只有 `.gitkeep` | **不通过** |
| 2 | **SeekDB 真实使用**：建库/建表、写入/查询，最好含 VECTOR + FULLTEXT | `SHOW INDEX`、行数、检索结果、版本 | VM 未安装；Windows 路径有文档先例但未实施 | **不通过（当前）/ 可实施（M1）** |
| 3 | **PowerContext 真实使用**：记忆写入、上下文准备、Task Outcome、跨重启持久化 | API 调用记录、重启后读取、数据行数 | 服务健康、接口/持久化成立；无资产接入；未重启实测 | **部分通过** |
| 4 | **MiniMax 平台开发证据**：MiniMax Code 会话/UID/模型调用/开发记录 | 会话截图、UID、模型返回、开发记录 | 已安装/已登录/已配置；无 MiniMax 项目会话；外部调用 401 | **部分通过** |
| 5 | **可复现验证**：至少 4 组场景，从零启动，无真实密钥，结果可核对 | 4 组脚本/预期输出、运行截图 | 无资产、无测试 | **不通过** |
| 6 | **提交合规**：目标分支、40 位 SHA、项目网站、截图、无密钥 | 分支/SHA、网站 URL、截图、密钥扫描 | 当前分支不对、无网站、无提交 | **不通过** |

**汇总：0 项通过，2 项部分通过，4 项不通过。**

### 7.3 逐项解释

#### 第 1 项：资产与源码 —— 不通过

没有任何 Python/JS/HTML 文件，没有 `pyproject.toml`/`requirements.txt`，没有 README、runbook、sample-data。评审无法启动任何东西。

#### 第 2 项：SeekDB —— 不通过（当前）

VM 内没有 seekdb；但 PyPI 有 Linux/Windows wheel，Qoder 文档声明 Windows 支持并使用 `pylibseekdb`（本次未复跑）。M1 需要：

- 选 Windows：Python 3.12 + `pip install pylibseekdb`，建 `documents`/`chunks`，`VECTOR(1024)` + HNSW + ngram FULLTEXT；
- 或选 VM：先装 Python 3.12（uv 独立版，不要用 apt 的 3.11 RC），再装 `pylibseekdb`，必要时重建 PowerContext 镜像。

#### 第 3 项：PowerContext —— 部分通过

服务侧证据充分：1.4.0、healthy、113 路径、TaskOutcome、86 张表、35 条记忆/工件、4 条处理意图。但“真实使用”要求资产调用它；当前零调用。另一个缺口是运行实例用 SQLite，不是 seekdb；如果官方要求 PowerContext-on-seekdb，需要重建。

#### 第 4 项：MiniMax —— 部分通过

MiniMax Code 的安装/登录/模型配置是真实证据；但“真实调用”在外部脚本层是 401。需要明确官方口径：

- 若只要求“用 MiniMax Code 开发并留下会话/UID”：可完成，M1 启动客户端即可；
- 若要求“项目运行时真实调用 MiniMax 模型”：需要平台 API key 或 Agent 代理，当前不具备。

#### 第 5 项：可复现验证 —— 不通过

没有 4 组场景、没有预期输出、没有截图。Qoder 模板的“三个核对点”（health、documents/chunks 行数、`SHOW INDEX`）可以作为 MiniMax 的最小验证骨架。

#### 第 6 项：提交合规 —— 不通过

当前 worktree 在 Gaode 分支；目标分支在另一个 worktree 且本地落后 origin 3 个提交；没有网站、没有 40 位提交 SHA、没有密钥扫描记录。

---

## 8. 阻塞项与风险

### P0（不解决就无法进入 M1）

| # | 阻塞项 | 影响 | 解决方向 |
|---|---|---|---|
| 1 | 当前 worktree 不在目标分支 | 提交会落到 Gaode 分支 | 新建专用 worktree，基于 `origin/2026-competition-ecosystem` |
| 2 | `minimax/` 为空 | 无资产可评审 | M1 从零实现 |
| 3 | VM 无 seekdb + 无 Python 3.11+ | 无法在 VM 内跑 seekdb | Windows 嵌入式，或 VM 装 Python 3.12 + `pylibseekdb` |
| 4 | MiniMax 外部调用 401 | 运行时模型调用不可用 | 用 MiniMax Code 代理，或申请平台 key |
| 5 | 官方六项原文缺失 | 可能做错验收方向 | 请 ChatGPT 提供原文后再定 M1 范围 |

### P1（会影响进度/稳定性）

| # | 风险 | 说明 | 缓解 |
|---|---|---|---|
| 6 | VM 资源紧张 | 1.8 GiB 可用内存、13 GB 磁盘、27 容器 | 优先 Windows；或 M1 停 Dify 栈（需批准） |
| 7 | PowerContext 只绑回环 | Windows 应用无法直连 `127.0.0.1:18000` | SSH 隧道，或应用放 VM，或改绑定（需批准） |
| 8 | 认证 token 注入 | 所有 API 调用需 Bearer token | 环境变量注入，禁止提交/日志 |
| 9 | 目标 SHA 不明确 | 本地 `d647275c` vs origin `52f5f60f` | 平台确认后锁定 |
| 10 | Qoder 资产未完全收尾 | UID/截图/网站仍“待补” | 不把 Qoder 当“已验收”，只当工程先例 |

---

## 9. 推荐的 M1 实施计划（仅建议，未执行）

### 9.1 先做三个决策

1. **官方六项原文**：拿到后逐条映射，不要用本报告的重构口径直接开工。
2. **运行时位置**：
   - **方案 A：VM 全量**（PowerContext + seekdb 都在 VM）——最贴合“VM 内 seekdb”，但需要 Python 3.12、`pylibseekdb`、可能重建镜像，资源紧张。
   - **方案 B：Windows 本地**（seekdb 嵌入式 + PowerContext SQLite）——与 Qoder 同构，Python 3.12 已有，资源充足；缺点是 PowerContext 不走 seekdb 后端。
   - **方案 C：混合**（VM 跑 PowerContext，Windows 跑应用，SSH 隧道）——不推荐，网络/认证复杂度高。
3. **目标 SHA**：`d647275c` 还是 `52f5f60f`。

**建议：先按方案 B 冲刺，保留方案 A 作为“官方强制 PowerContext-on-seekdb”时的回退。** 理由：Qoder 的依赖与 runbook 声明 Windows 10/11 + Python 3.12 + `pylibseekdb` 可用（本次未复跑）；VM 只有 1.8 GiB 可用内存，且 Dify 栈不能被随意停。

### 9.2 阶段计划

| 阶段 | 工作 | 产出 | 预计 |
|---|---|---|---|
| M1-0 | 确认六项原文、SHA、运行时方案 | 一页决策记录 | 0.5 天 |
| M1-1 | 新建 worktree + `minimax/` 骨架 | 分支、README、SKILL.md、目录 | 0.5 天 |
| M1-2 | seekdb 业务库 + 8 篇示例数据 | `documents`/`chunks`、VECTOR + FULLTEXT、入库脚本 | 1–2 天 |
| M1-3 | PowerContext 接入 | scope、6 类记忆、context/prepare、TaskOutcome | 1 天 |
| M1-4 | MiniMax Code 技能 + 任务状态机 | 可恢复任务、4 组场景、失败处理 | 1 天 |
| M1-5 | 网站/截图/开发记录/runbook | 静态站点、6 张真实截图、UID/会话 | 1 天 |
| M1-6 | 自测 + 干净克隆复现 + 提交 | 测试日志、SHA、平台材料 | 0.5 天 |

### 9.3 资产结构建议

```text
minimax/
  README.md
  SUBMISSION.md
  SKILL.md                    # MiniMax Code 项目技能（触发/边界/流程/失败处理）
  pyproject.toml              # Python 3.12；pylibseekdb；fastapi/uvicorn
  .env.example                # 只放变量名，不放真实值
  src/minimax_app/
    main.py                   # FastAPI + 静态前端
    db.py                     # seekdb 连接、VECTOR/FULLTEXT schema
    ingest.py                 # 8 篇示例资料切块入库
    retrieval.py              # 向量 + 全文 + 结构化过滤
    memory.py                 # PowerContext 客户端
    tasks.py                  # 任务状态机 + TaskOutcome 持久化
  scripts/
    ingest.py
    query_seekdb.py
    verify_persistence.py
  sample-data/                # 8 篇原创资料
  examples/                   # 4 组验证输入/预期输出
  tests/
  site/index.html             # 静态项目网站
  docs/
    runbook.md
    validation.md
    architecture.md
    minimax-dev-record.md     # UID/会话/截图
```

### 9.4 四条验收场景建议

1. **记忆跨会话**：写入 topic/preference/progress → 重启应用 → `context/prepare` 仍能召回。
2. **seekdb 混合检索**：同一问题分别走向量、全文、结构化过滤，结果可解释。
3. **任务中断恢复**：执行到一半记录 `TaskOutcome(status=partial, remaining_work=[...])` → 重启 → 从 `remaining_work` 继续。
4. **失败如实记录**：注入一个失败步骤，记录 `checks.status=failed`，不把 ordinary turn end 当成完成。

### 9.5 提交前检查

- [ ] 分支是 `2026-competition-ecosystem` 的专用子分支，基线 SHA 已确认
- [ ] 只提交 `minimax/`，无 Gaode/Dify 文件
- [ ] 干净克隆后按 runbook 可跑
- [ ] 4 组场景全部通过，截图真实
- [ ] seekdb 版本/索引/行数有命令输出
- [ ] PowerContext 写入/召回/重启持久化有日志
- [ ] MiniMax Code 会话/UID/开发记录已补
- [ ] 网站无痕窗口可访问
- [ ] `git grep` 无 token/key/真实密码
- [ ] 平台填写的 40 位 SHA 与实际提交一致

---

## 10. 明确未验证的项（UNKNOWN）

| # | 未验证项 | 原因 | 需要在 M1 补什么 |
|---|---|---|---|
| 1 | 官方 MiniMax 六项原文 | 仓库/网络/本地均未找到 | 由 ChatGPT/用户提供原文 |
| 2 | MiniMax 平台 UID / 账号身份 | 未读取凭据内容 | 在 MiniMax Code 中查看并截图 |
| 3 | 官方是否接受“仅用 MiniMax Code 开发”而非运行时 API 调用 | 题面缺失 | 官方口径确认 |
| 4 | PowerContext 重启后数据是否仍在 | 重启服务违反 M0 约束 | M1 做写入→重启→读取测试 |
| 5 | PowerContext 在 seekdb 后端下所有功能是否正常 | 未安装 seekdb | M1 在 Linux 或容器中验证 |
| 6 | VM 在 1.8 GiB 可用内存下跑 seekdb + PowerContext 的稳定性 | 未安装、未压测 | M1 资源评估/停 Dify |
| 7 | 目标 SHA 是 `d647275c` 还是 `52f5f60f` | 平台规则未在本地文档中明确 | 平台/ ChatGPT 确认 |
| 8 | Windows `pylibseekdb` 在 Python 3.13 下的实际运行 | 当前只验证了 wheel 存在与 Qoder 文档 | M1 用 3.12 基线，3.13 作为可选 |
| 9 | Docker Hub / PyPI 在评测环境的可达性 | 只验证了当前网络 | 提交前在干净环境复现 |
| 10 | 是否存在仓库外的官方 starter/模板 | 未发现 | 向官方/ ChatGPT 确认 |

---

## 11. 最终 M0 判定

**M0 不通过，禁止直接进入提交。**

当前状态可以概括为：

- **有服务**：PowerContext 1.4.0 真实运行，接口与持久化设计成立；
- **有工具**：MiniMax Code 已安装、已登录、模型已配置；
- **有先例**：Qoder 在同一分支上给出了 seekdb + PowerContext 的工程模板；
- **没有资产**：`minimax/` 是空的；
- **没有运行时闭环**：seekdb 未安装、MiniMax 外部调用 401、PowerContext 未被资产接入；
- **没有合规提交**：当前分支不对、目标 SHA 未锁定、网站/截图/开发记录全无。

**建议下一步：把本报告交给 ChatGPT 复核，先确认第 0.1 节的三个问题，再决定 M1 是走 Windows 方案 B 还是 VM 方案 A。在复核前不要开始写 `minimax/` 代码，也不要在当前 Gaode worktree 上提交。**

---

## 附录 A：关键证据命令（只读）

```powershell
# Git
git rev-parse --git-dir
git rev-parse --git-common-dir
git log -1 --format='%H%n%ad%n%s' --date=iso
git status --porcelain=v1
git worktree list --porcelain
git rev-parse 2026-competition-ecosystem origin/2026-competition-ecosystem
git ls-tree -r --name-only HEAD -- minimax/
git ls-tree -r --name-only origin/2026-competition-ecosystem -- minimax/
git log --all --oneline -- minimax/
git diff --stat 2026-competition-ecosystem..HEAD

# VM / Docker
ssh -i <key> xkr@192.168.253.128 "docker ps"
ssh -i <key> xkr@192.168.253.128 "docker exec powercontext powercontext --version"
ssh -i <key> xkr@192.168.253.128 "docker exec powercontext python --version"
ssh -i <key> xkr@192.168.253.128 "docker exec powercontext python -c 'import pylibseekdb'"
ssh -i <key> xkr@192.168.253.128 "ss -ltnp"
ssh -i <key> xkr@192.168.253.128 "docker images"

# PowerContext
curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:18000/health/ready   # 200
curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:18000/openapi.json # 401

# PyPI
Invoke-RestMethod https://pypi.org/pypi/pylibseekdb/json
Invoke-RestMethod https://pypi.org/pypi/powercontext/json

# MiniMax
python llm_call.py --config ~/.minimax/config.yaml --list
python llm_call.py --config ~/.minimax/config.yaml --model minimax/MiniMax-M3.1-Flash --max-tokens 16 --prompt "只回复两个字符：OK"
```

## 附录 B：官方原文缺失的证据

- `git log --all --oneline -- minimax/` 只有 `d647275c` 初始化提交；
- `git grep -n "六项\|必做\|MiniMax 赛题"` 在仓库内无命中；
- `D:\OceanBase-2026\wsl-tmp\NEXT_TASKS_INDEX.md` 只有任务索引，没有 MiniMax 题面；
- 公开检索（Bing/中文搜索）未找到 MiniMax 赛道题面；
- 因此本报告第 7 节明确标注为“重构口径”，不作为官方原文引用。

## 附录 C：本报告未做的事

- 未安装 seekdb / `pylibseekdb` / PowerContext 依赖
- 未启动/停止/重启任何服务
- 未切换分支、未 commit、未 push
- 未修改 `minimax/`、`gaode/`、`qoder/`、`dify/`
- 未打印或落盘任何真实密钥值
- 未执行官方六项验收
- 未在 VM 内做 seekdb 建库/检索/压测
- 未做 PowerContext 重启持久化实测