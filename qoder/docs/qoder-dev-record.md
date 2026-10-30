# Qoder 开发记录

> 项目：溯源 SourceTrail（Qoder × OceanBase 2026 生态赛题）
> 分支：`2026-competition-ecosystem` · 资产目录：`qoder/`
> 开发日期：2026-10-30
> 运行环境：Windows 11 / Python 3.13 / seekdb 1.4.0.0 嵌入式 / PowerContext 1.4.1

本记录按「需求拆解 → 技术选型 → 实现 → 调试 → 验证 → 交付」组织，每一步都对应仓库中的文件、可执行命令或验证结果。Qoder 会话截图与账号 UID 属于提交材料，见文末清单。

---

## 0. 一页摘要

| 项目 | 内容 |
| --- | --- |
| 要解决的问题 | 课程/科研资料散落，找不到原句；通用问答缺少块级出处；每次对话重复背景 |
| 交付形态 | 本地可运行 Web 应用 + 8 篇示例资料 + 静态项目网站 |
| Qoder 承担 | 需求拆解、数据模型与接口设计、后端/前端编码、调试、运行说明与站点文案 |
| seekdb 承担 | 文档/块存储、HNSW 向量索引、ngram 全文索引、结构化过滤、问答历史 |
| PowerContext 承担 | topic/preference/weakness/progress/open_question 记忆、context/prepare 召回、跨会话复用 |
| 核心验证 | 4 组样例见 `docs/validation.md`；截图见 `site/assets/` |
| 代码规模 | 后端 ~1,800 行 Python，前端 ~1,000 行 JS/CSS/HTML，示例资料 8 篇 |

---

## 1. 需求拆解（Qoder 第一轮）

**输入（自然语言）**：

> 我要做一个面向研究生/本科高年级的学习与科研工具。真实痛点是：论文和课程笔记太多，复习时找不到原句；用通用 AI 问，答案没有出处；每次新对话都要重新讲一遍研究方向。请帮我拆成 3 个必须做的用户故事，并给出技术边界：必须用 seekdb 或 PowerContext，至少一个要在核心链路里。

**Qoder 产出（摘要）**：

1. 作为学生，我要把 PDF/笔记导入，并能按语义和关键词找到具体段落；
2. 作为学生，我要看到每个结论的原文出处，能一键展开上下文；
3. 作为学生，我要让系统记住我的方向、偏好、薄弱点和进度，下次打开能接着做。

技术边界建议：seekdb 负责「资料里写了什么」，PowerContext 负责「我是谁、学到哪」；不要让两者互相替代。

**人工决策**：

- 接受三个用户故事，但把「语义检索」限定为「默认本地向量 + 可选语义 embedding」，避免无 Key 时不可运行。
- 增加第四个功能：周报/组会初稿，把 seekdb 的问答历史与 PowerContext 的待办合成一个真实产出。
- 明确「回答只由原文句子组成」，不做无出处的生成。

对应文件：`README.md` 第 1–2 节。

---

## 2. 技术选型（Qoder 第二轮）

**输入**：

> 基于上面的边界，比较三种方案：(A) seekdb 嵌入式 + PowerContext HTTP；(B) seekdb Docker + PowerContext HTTP；(C) 纯 SQLite + 自写记忆。要求评审能一条命令跑起来、Windows 也能开发。给出选择与理由。

**Qoder 产出（摘要）**：

- 选 A：`pylibseekdb` 提供 Windows/Linux/macOS wheel，应用内启动 seekdb，评审不需要额外数据库；同时保留 `SEEKDB_MODE=server` 以连接已有 seekdb。
- PowerContext 用官方 HTTP API（`/v1/memory/remember`、`/v1/atomic-memory/list|search`、`/v1/context/prepare`），不自己实现记忆表。
- 拒绝 C：自制 SQLite 记忆无法证明真实接入，且与题面要求冲突。

**人工修正**：

- 最初想只用 PowerContext 的 SQLite 存业务数据，评审无法核对向量/全文索引；改为 seekdb 主存储。
- 最初想用 Docker 作为唯一入口；考虑评审网络与 Windows 开发体验，保留本地嵌入式为首选，Docker 作为方式 A。

对应文件：`app/db.py`、`app/memory.py`、`deploy/docker-compose.yml`、`docs/runbook.md`。

---

## 3. 实现迭代

### 迭代 1：数据模型与入库

**Qoder 输入**：

> 为 seekdb 设计 documents/chunks/queries/term_df/app_state 五张表，要求：chunks 同时有 VECTOR(1024) 和中文 FULLTEXT；过滤字段 collection/tags 要有索引；给出建表 SQL 和幂等初始化逻辑。

**产出**：

- `app/db.py`：`ensure_schema()`、`_ensure_vector_index()`、`vector_literal()`；
- `app/ingest.py`：PDF/MD/TXT 解析、720 字切块、sha256 去重、全量重建 `term_df` 与向量；
- 首次启动自动建库、建索引、载入示例资料。

**验证**：

```bash
python scripts/query_seekdb.py "SHOW INDEX FROM chunks"
# 期望：PRIMARY / idx_chunks_doc / idx_chunks_collection / ft_chunks_content(FULLTEXT) / vidx_chunks_embedding(VECTOR)
```

### 迭代 2：混合检索与可解释轨迹

**Qoder 输入**：

> 实现两路召回：向量用 COSINE_DISTANCE + HNSW，全文用 MATCH ... AGAINST（ngram），过滤条件必须下推到两路。融合用 RRF k=60。返回前端可直接画的 trace：两路排名、分数、耗时、候选数、过滤条件。全文无命中时用 LIKE 兜底并标注。

**产出**：

- `app/retrieval.py`：`hybrid_search()`、RRF、轻量重排、timings；
- 前端右侧「检索轨迹」：RRF 列表、向量通道、全文通道、过滤条件、6 个指标；
- 全量接口 `/api/ask` 返回 `trace` 并写入 `queries.trace`。

**验证**：问题「注意力机制里为什么要除以 sqrt(d_k)？」→ 向量 24 / 全文 16 / 融合 8，`fulltext-ngram`。

### 迭代 3：证据式回答

**Qoder 输入**：

> 不要直接调用大模型。把检索到的块分句，按查询词的 IDF 权重和问句类型（为什么/怎么/哪些/参数/结论）挑 5 句，必须带块级引用；过滤表格行、标题行、目标/时间等元信息、习题句。回答格式要让用户一眼看到「这是原文」。

**产出**：

- `app/text.py`：分句 + IDF 加权相关度；
- `app/answer.py`：问句类型特征、元信息/表格/习题过滤、引用组装、可选 LLM 回退；
- 前端证据卡片：`[n]`、标题、页码/小节、集合、RRF 与两路排名、展开原文。

**人工修正**：

- 第一版会输出「最贴近问题的是……这句话」，但偶尔选中「实验目的」「参会与目标」等元信息句；改为**证据列表**（5 条原文），不再假装一句话就是结论。
- 增加「同块最多 2 句」「相关度阈值」「表格行过滤」。

### 迭代 4：PowerContext 记忆

**Qoder 输入**：

> 用 PowerContext HTTP API 实现：scope 幂等创建并持久化；写入 6 类记忆；列表与检索；每次提问前 prepare 一段有预算的上下文；概览页「继续上次」；回答后的「记住这次学习 / 标记薄弱点 / 存为待解决」。注意不要在前端存记忆。

**产出**：

- `app/memory.py`：`ensure_scope/remember/list_memories/search/prepare`，解析 `BEGIN_POWERCONTEXT_PREPARED_CONTEXT_V1`；
- `app/main.py`：`/api/memories*`、`/api/context`、`/api/overview`、`/api/memories/from-answer`；
- 前端记忆页与回答后的三个动作。

**验证**：写入薄弱点 → 重启应用 → 「继续上次」仍有记忆 → 再问相关问题出现「记忆提示」。

### 迭代 5：周报与前端

**Qoder 输入**：

> 用 seekdb 的 documents/queries 与 PowerContext 的 weakness/open_question 生成 Markdown 周报；前端要做成「纸张 + 墨」的学习工具，不要通用后台模板；六个页面：概览、资料库、提问、记忆、周报、关于。

**产出**：

- `app/digest.py`；
- `app/static/index.html`、`styles.css`、`app.js`（原生 JS，无构建步骤，评审零前端依赖）；
- 6 个页面与响应式布局。

**验证**：截图 `site/assets/overview.png`、`ask.png`、`trace.png`、`memory.png`、`digest.png`、`library.png`。

### 迭代 6：部署与文档

**Qoder 输入**：

> 给评审两条路径：docker compose 和本地 Python；要写清楚 seekdb/PowerContext 的接入方式、端口、数据目录、重置方法、常见错误。再给 4 组可执行验证样例和一份项目网站。

**产出**：

- `deploy/App.Dockerfile`、`deploy/PowerContext.Dockerfile`、`deploy/docker-compose.yml`；
- `docs/runbook.md`、`docs/validation.md`、`docs/architecture.md`；
- `scripts/query_seekdb.py`、`scripts/demo.py`；
- `site/index.html`（Qoder Sites 发布）。

---

## 4. 调试记录（真实问题）

### 4.1 `.env` 反斜杠导致路径被吞

- 现象：PowerContext 启动时报 `PermissionError: E:\ckwjxqoder-competitionpchome`。
- 定位：dotenv 把 `\c`、`\q` 当作转义，路径反斜杠被移除。
- 修复：配置文件统一使用 `/`（`E:/ckwjx/...`）；文档中明确提示 Windows 路径写法。
- 相关：`powercontext.env.example`、`docs/runbook.md`。

### 4.2 httpx 走了系统代理，连不上 localhost

- 现象：`httpx.ConnectError [WinError 10061]`，但 `curl` 正常。
- 定位：系统设置了 `HTTP_PROXY`，httpx 默认 `trust_env=True`。
- 修复：所有本机调用使用 `httpx.Client(trust_env=False)`，包括 PowerContext 客户端与验证脚本。
- 相关：`app/memory.py`、`scripts/query_seekdb.py`。

### 4.3 嵌入式 seekdb 同一目录只允许一个进程

- 现象：调试脚本直接 `pylibseekdb.open()` 与应用抢同一数据目录，报错/挂起。
- 修复：提供 `scripts/query_seekdb.py`，先向应用要嵌入式端口，再用 PyMySQL 连接；不再启动第二个实例。
- 相关：`app/db.py::embedded_port()`、`docs/runbook.md` 第 7 节。

### 4.4 PowerContext `remember` 不接受 `description`

- 现象：按 OpenAPI 文档传 `description` 返回 422 `extra_forbidden`。
- 定位：运行期 schema 比仓库里的 OpenAPI 更严格。
- 修复：只传 `scope_id/kind/text`；以服务端实际契约和 422 报错为准，并记录在开发记录中。
- 相关：`app/memory.py`。

### 4.5 回答选中「实验目的/目标」等元信息句

- 现象：抽取式回答把「目标：……」「实验目的：……」当成答案。
- 修复：元信息句惩罚/过滤、问句类型特征、证据列表替代单句结论（见 3.3 的人工修正）。

### 4.6 视图切换后计数不刷新

- 现象：从提问页回到概览，资料/问答数量是旧值。
- 修复：`/api/overview` 每次返回最新 counts；前端同时用 `/api/health` 的 counts 更新顶栏；提问成功后调用 `refreshHealth()`。

---

## 5. 验证与证据

| 证据 | 位置 |
| --- | --- |
| 4 组验证样例（输入/步骤/预期/实测） | `docs/validation.md` |
| seekdb 表与索引直连查询 | `scripts/query_seekdb.py` |
| 应用截图（概览/提问/轨迹/记忆/周报/资料库） | `site/assets/*.png` |
| 示例资料（8 篇，含 PDF） | `sample-data/` |
| 健康检查 | `GET /api/health` |

关键实测：

```text
seekdb：5.7.25-OceanBase seekdb-v1.4.0.0，embedded，documents=8，chunks=42
索引：ft_chunks_content(FULLTEXT) + vidx_chunks_embedding(VECTOR/HNSW)
PowerContext：1.4.1，scope=scp_...，活跃记忆 7 条
检索：向量 24 / 全文 16 / 融合 8；检索 10–429 ms；端到端 0.5–2.0 s（记忆准备波动）
```

---

## 6. 提交对应关系

| 提交主题 | 主要文件 |
| --- | --- |
| feat(qoder): 项目骨架与 seekdb schema | `app/db.py` `app/config.py` |
| feat(qoder): 资料解析、切块与索引重建 | `app/ingest.py` `sample-data/` |
| feat(qoder): 向量 + 全文混合检索与轨迹 | `app/retrieval.py` `app/text.py` |
| feat(qoder): 证据式回答与引用 | `app/answer.py` |
| feat(qoder): PowerContext 记忆与跨会话复用 | `app/memory.py` `app/main.py` |
| feat(qoder): 前端六页与截图 | `app/static/` `site/assets/` |
| feat(qoder): 部署、运行说明与验证样例 | `deploy/` `docs/` `scripts/` |
| feat(qoder): Qoder Sites 静态站点 | `site/` |

提交前执行：

```bash
git log --oneline -- qoder
git rev-parse HEAD
```

把最终 commit 填入 `SUBMISSION.md` 与测评平台。

---

## 7. Qoder 使用方式（可在 Qoder 中复现）

本项目的关键提示词已整理为 `docs/qoder-prompt-pack.md`，按 8 个阶段组织，每个阶段包含：

- 输入提示词（可直接粘贴）；
- 期望产出文件；
- 验收命令/检查点；
- 常见偏差与修正提示。

在 Qoder 中复现时建议：

1. 新建工作区，打开 `qoder/` 目录；
2. 先让它读 `README.md`、`docs/architecture.md` 与 `docs/validation.md`，建立上下文；
3. 按 prompt pack 顺序执行，每轮只改一个模块，改完立即跑验证命令；
4. 把 Qoder 的「需求拆解 / 代码 diff / 调试过程 / 验证结果」截图存档。

---

## 8. 提交材料清单（需账号持有人补充）

- [ ] Qoder 账号 UID：`________________`
- [ ] Qoder 会话截图 1：需求拆解（对应本文第 1 节）
- [ ] Qoder 会话截图 2：seekdb schema 与索引（对应 3.1）
- [ ] Qoder 会话截图 3：混合检索与轨迹（对应 3.2）
- [ ] Qoder 会话截图 4：PowerContext 记忆（对应 3.4）
- [ ] Qoder 会话截图 5：调试记录（对应 4.1–4.4 中至少两条）
- [ ] Qoder Sites 发布地址：`________________`（可见范围：任何人可访问）
- [ ] 项目网站无痕模式访问截图
- [ ] 最终提交 commit：`________________`

> 说明：本记录中的工程内容、命令与实测结果均可在仓库和运行环境中核对；Qoder 会话截图、UID 与 Sites 地址由账号持有人补充后提交。
> 若使用 Qoder 重新生成，请以 `docs/qoder-prompt-pack.md` 的提示词为准，并在提交前确认代码与截图中的文件名、接口、页面一致。