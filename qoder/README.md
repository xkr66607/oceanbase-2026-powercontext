# 溯源 SourceTrail

> 让每个结论，都回得到原句。

**面向课程复习与科研阅读的个人证据工作台。** 把论文、课程笔记、实验记录导入 [seekdb](https://github.com/oceanbase/seekdb)，提问时用「向量 + 中文全文 + 结构化过滤」混合检索找到原文，回答只由原文句子组成并给到块级引用；[PowerContext](https://github.com/oceanbase/powercontext) 记住你的研究方向、偏好、薄弱点和进度，下次打开直接继续。

<p align="center">
  <img src="site/assets/overview.png" alt="溯源概览页" width="920">
</p>

- 技术栈：Python 3.12 / FastAPI / seekdb 1.4（嵌入式 `pylibseekdb`）/ PowerContext 1.4.1 / 原生 JS
- 默认**离线可跑**：本地 TF-IDF n-gram 向量 + seekdb ngram 全文索引，不依赖外部模型 API
- 可选接入 OpenAI 兼容的 embedding / chat API，表结构与检索链路不变

---

## 1. 解决的三个真实痛点

| 痛点 | 现状 | 溯源的做法 |
| --- | --- | --- |
| 找不到原句 | 笔记、PDF、聊天记录散落；搜索只能搜标题 | 文档切块入库，seekdb 同时建向量索引与中文 ngram 全文索引，检索结果落到 `chunk` 级 |
| 回答不可信 | 通用 RAG 只给一段话，引用停在文档名 | 回答由原文句子组成，每句带 `[n]` 编号；证据卡片可展开上下文、文档标题与页码/小节 |
| 每次从零开始 | 新开会话要重新讲研究方向、偏好和进度 | PowerContext 持久化 topic / preference / weakness / progress / open_question，每次提问前按问题准备有界上下文 |

## 2. 核心功能

### 2.1 资料入库与块级证据

- 支持 PDF / Markdown / TXT；PDF 按页提取文字，保留页码。
- 按 720 字目标切块、100 字左右重叠；块内保留标题、集合、标签。
- 写入 `documents`、`chunks`，自动重建词频与全部向量。

### 2.2 混合检索与可解释轨迹

- 向量通道：`VECTOR(1024)` + HNSW 索引，余弦距离，取 24 个候选。
- 全文通道：`FULLTEXT ... WITH PARSER ngram`，中文无需外部分词，取 24 个候选。
- 结构化过滤：集合 / 标签 / 文档 id 下推到两路查询。
- 融合：RRF（k=60），再叠加小节命中、习题惩罚与「最佳句相关度」做轻量重排。
- 右侧「检索轨迹」展示两路排名、RRF 分数、各阶段耗时与过滤条件，便于核对 seekdb 的真实作用。

<p align="center">
  <img src="site/assets/trace.png" alt="检索轨迹" width="420">
</p>

### 2.3 证据式回答

- 默认不调用大模型：从检索结果中抽取 5 条最相关的原文句子，按相关度排序并标注引用。
- 引用的元数据包括 `chunk_id`、文档标题、页码/小节、集合、来源类型、两路排名与 RRF 分数。
- 可选配置 LLM：在严格引用约束下改写，回答中若没有 `[n]` 引用则自动回退到抽取式。

### 2.4 长期记忆与跨会话继续

- 记忆类型：研究主题、回答偏好、薄弱点、学习进度、待解决问题、随手记。
- 写入：`POST /v1/memory/remember`；列表、检索、上下文准备分别对应 PowerContext 的 `atomic-memory/list`、`atomic-memory/search`、`context/prepare`。
- 召回：每次提问前准备最多 3.5KB 上下文；概览页的「继续上次」优先使用 prepare 结果，未命中时展示最近记忆。
- 复用：重启应用、甚至重建 seekdb 业务库后，scope 与记忆仍然存在（scope id 通过幂等键恢复）。

<p align="center">
  <img src="site/assets/memory.png" alt="记忆页" width="920">
</p>

### 2.5 组会 / 周报初稿

从本周入库资料、问答记录和长期记忆生成 Markdown：读过的资料、已解决的问题（带出处）、仍待解决、下周建议。可直接下载 `.md`。

<p align="center">
  <img src="site/assets/digest.png" alt="周报页" width="920">
</p>

## 3. 架构

```mermaid
flowchart LR
  U[浏览器] -->|HTTP| APP[FastAPI 应用]
  APP -->|PyMySQL / MySQL 协议| S[(seekdb 1.4)]
  S --> DOC[documents / chunks]
  S --> VEC[VECTOR 1024 + HNSW]
  S --> FTS[FULLTEXT ngram]
  S --> QRY[queries / term_df / app_state]
  APP -->|HTTP API| PC[PowerContext 1.4.1]
  PC --> MEM[Atomic Memory / PreparedContext]
  PC --> SQL[(SQLite 持久化)]
```

目录：

```text
qoder/
├── app/                 # FastAPI 后端 + 单页前端
│   ├── main.py          # 路由、启动生命周期、错误处理
│   ├── db.py            # seekdb 连接、schema、索引
│   ├── ingest.py        # 解析、切块、入库、重建索引
│   ├── retrieval.py     # 向量 + 全文 + 过滤 + RRF 重排
│   ├── answer.py        # 抽取式回答、记忆提示、可选 LLM
│   ├── memory.py        # PowerContext 客户端
│   ├── digest.py        # 周报
│   ├── text.py          # 分句与 IDF 加权
│   └── static/          # index.html / app.js / styles.css
├── sample-data/         # 8 篇原创示例资料 + manifest
├── scripts/             # demo.py / query_seekdb.py
├── deploy/              # Dockerfile × 2 + docker-compose.yml
├── docs/                # 运行说明、验证样例、架构、Qoder 开发记录
└── site/                # 可直接发布到 Qoder Sites 的静态站点
```

## 4. seekdb 与 PowerContext 的分工

| 组件 | 负责什么 | 在哪些功能里被真实调用 |
| --- | --- | --- |
| **seekdb** | 业务数据、向量、全文、结构化过滤、问答历史 | 资料入库、混合检索、证据回查、周报、`/api/health` 版本检查 |
| **PowerContext** | 长期记忆、按问题准备上下文、记忆检索 | 「继续上次」、每次提问前的记忆召回、回答后的记忆写入、记忆页 |

一句话：**seekdb 记住「资料里写了什么」，PowerContext 记住「你是谁、学到哪、哪里薄弱」。**

## 5. 快速开始

### 5.1 Docker（推荐，2 个容器）

```bash
cd qoder/deploy
docker compose up --build -d
# 打开 http://localhost:8080
```

首次启动会自动创建 seekdb 业务库与索引、创建 PowerContext scope，并载入 8 篇示例资料。健康检查：

```bash
curl http://localhost:8080/api/health
```

### 5.2 本地 Python

```bash
cd qoder
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 终端 A：PowerContext（另装一次服务端）
pip install "powercontext[builtin,server,cli]==1.4.1"
powercontext server run --env-file powercontext.env.example --host 127.0.0.1 --port 8001

# 终端 B：溯源
python -m uvicorn app.main:app --host 127.0.0.1 --port 8080
```

默认 `SEEKDB_MODE=embedded`，seekdb 随应用进程启动，数据在 `qoder/data/seekdb`。若已有 seekdb 服务，设置 `SEEKDB_MODE=server` 和 `SEEKDB_HOST/PORT` 即可。

完整步骤、配置项、Docker/本地两种方式的排错见 **[docs/runbook.md](docs/runbook.md)**。

## 6. 验证样例

至少 4 组可按步骤执行的样例，包含初始数据、输入、预期结果和「seekdb / PowerContext 实际发挥作用」的核对方式，见 **[docs/validation.md](docs/validation.md)**。快速自检：

```bash
# 查看 seekdb 中真实的表、索引与行数（应用运行中执行）
python scripts/query_seekdb.py
python scripts/query_seekdb.py "SHOW INDEX FROM chunks"
```

## 7. Qoder 开发记录

- **[docs/qoder-dev-record.md](docs/qoder-dev-record.md)**：需求拆解、技术选型、关键迭代、调试记录、提交对应关系。
- **[docs/qoder-prompt-pack.md](docs/qoder-prompt-pack.md)**：可在 Qoder 中逐条复现的提示词，含每步应产生的文件与验收点。

> 说明：仓库中的工程内容、运行日志、截图与验证记录均可核对；Qoder 账号 UID 与会话截图属于提交材料，需在提交前由账号持有人补充（见开发记录文末清单）。

## 8. 使用效果与边界

当前版本为**开发者自测 + 示例数据验证**，尚未公开招募真实用户，因此不宣称使用人数或提效百分比。已核对的工程指标：

- 8 篇示例资料 → 42 个证据块，入库与全量重建索引约 10 秒（Windows 笔记本，嵌入式 seekdb）。
- 检索耗时 10–110 ms（两路各 24 候选 + RRF）；端到端问答 0.5–2.0 秒（其中 PowerContext prepare 约 0.3–1.7 秒，波动较大）。
- 跨会话记忆复用：重启应用后 scope 与 7 条记忆保持不变，「继续上次」可恢复。

局限：

- 默认向量是本地字符 n-gram TF-IDF，强在字面与术语匹配，弱在同义改写；需要更强语义时配置 `EMBEDDING_API_*`。
- 抽取式回答不会替用户下结论，适合「找证据」，不适合「代写综述」。
- 扫描版 PDF 需要先 OCR。
- 单进程嵌入式 seekdb 适合个人与小团队；多人并发请切到 server 模式。

## 9. 目录与材料

| 材料 | 位置 |
| --- | --- |
| 运行说明 | [docs/runbook.md](docs/runbook.md) |
| 验证样例 | [docs/validation.md](docs/validation.md) |
| 架构与数据模型 | [docs/architecture.md](docs/architecture.md) |
| Qoder 开发记录 | [docs/qoder-dev-record.md](docs/qoder-dev-record.md) |
| Qoder 提示词包 | [docs/qoder-prompt-pack.md](docs/qoder-prompt-pack.md) |
| 提交清单 | [SUBMISSION.md](SUBMISSION.md) |
| 项目网站 | [site/index.html](site/index.html) |

## 10. 许可与致谢

- 业务代码：Apache-2.0。
- 示例资料为原创课程笔记与实验记录，仅用于演示。
- 感谢 OceanBase 团队开源的 seekdb 与 PowerContext；API 契约参考 `oceanbase/powercontext` 的 OpenAPI 文档。