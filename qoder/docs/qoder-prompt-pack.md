# Qoder 提示词包（Prompt Pack）

按顺序把提示词粘贴到 Qoder 工作区即可复现「溯源 SourceTrail」。每条都给出**期望产出**与**验收命令**；如果 Qoder 的产出偏离，按「纠偏提示」追加一句。

> 前置：打开 `qoder/` 目录，让 Qoder 先读 `README.md`、`docs/architecture.md`、`docs/validation.md`。
> 原则：一轮只改一个模块，改完立即跑验收，不要一次性生成全部代码。

---

## 提示词 1 · 需求拆解

```text
你是我的产品/技术搭档。先不要写代码。请阅读 README.md 与 docs/validation.md，然后：
1. 用 3 个用户故事描述「课程复习 / 科研阅读」的真实痛点；
2. 给出 MVP 的功能边界（必须做 / 暂不做）；
3. 明确 seekdb 与 PowerContext 各自负责什么，不能互相替代；
4. 列出 4 个可执行的验收场景（输入、预期输出、如何核对指定技术真的生效）。
输出一份 1 页纸的 spec，写到 docs/spec.md。
```

**期望产出**：`docs/spec.md`，含用户故事、功能边界、技术分工、4 个验收场景。

**验收**：spec 中每个场景都能在 `docs/validation.md` 找到对应步骤。

**纠偏**：如果它把「记忆」写成前端 localStorage，追加：
> 记忆必须落在 PowerContext，前端只能通过 HTTP API 读写；请重写技术分工。

---

## 提示词 2 · seekdb 数据模型

```text
只改 app/db.py 与 app/config.py，不要动前端。为 seekdb 设计并实现：
- documents：文档元数据，content_hash 唯一；
- chunks：块级正文、标题、集合、标签，embedding VECTOR(1024)，FULLTEXT ngram，VECTOR INDEX HNSW；
- queries：问答历史（answer_md / citations / trace 用 LONGTEXT 存 JSON）；
- term_df：本地 TF-IDF 的 df；
- app_state：保存 PowerContext scope_id。
要求：幂等建库建表；向量索引先查 information_schema 再建；支持 SEEKDB_MODE=embedded/server。
给出建表 SQL、索引 SQL 和 ensure_schema() 的实现。
```

**期望产出**：`app/db.py` 可独立运行，`python -c "from app.db import db; db.ensure_schema()"` 成功。

**验收**：

```bash
python scripts/query_seekdb.py "SHOW INDEX FROM chunks"
# 必须看到 FULLTEXT 与 VECTOR 两个索引
```

**纠偏**：如果它用 JSON 类型存 citations，追加：
> seekdb 版本兼容性优先，citations/trace 用 LONGTEXT 存 UTF-8 JSON 字符串。

---

## 提示词 3 · 解析、切块与索引重建

```text
只改 app/ingest.py 与 sample-data/。实现：
- PDF 用 pypdf 按页提取，heading 记为「第 N 页」；
- Markdown 按标题切段，保留小节标题；
- 720 字目标切块、约 100 字重叠，单块不超过 1200 字；
- sha256(正文) 去重；
- 入库后全量重建 term_df 与所有 chunk 向量（个人库规模小，全量更一致）。
另外写 scripts/demo.py 的入库部分与 8 篇原创示例资料（manifest.json 描述 title/collection/tags）。
```

**期望产出**：上传一篇 PDF 后 `/api/docs` 的 `chunk_count > 0`，`/api/chunks/{id}` 能返回原文。

**验收**：

```bash
curl -X POST http://127.0.0.1:8080/api/seed
curl http://127.0.0.1:8080/api/docs
# documents=8, chunks=42
```

---

## 提示词 4 · 混合检索与轨迹

```text
只改 app/retrieval.py 与 app/text.py。实现 hybrid_search(question, collection, tags, doc_ids, top_k)：
- 向量路：ORDER BY COSINE_DISTANCE(embedding, q) LIMIT 24；
- 全文路：MATCH(content) AGAINST(q) LIMIT 24，失败或无命中用 LIKE 兜底并标注；
- 两路都下推 collection/tags/doc_id 过滤；
- RRF k=60 融合；再做轻量重排（小节命中 + 习题惩罚 + 最佳句相关度），并在 trace 里同时给出 rrf 与 final；
- trace 包含两路 top 列表、分数、排名、耗时、候选数、过滤条件、fulltext_mode。
返回 {results, trace, idf, n_chunks}，不要把 idf 放进 API 响应。
```

**验收**：问题「注意力机制里为什么要除以 sqrt(d_k)？」→ 向量 24 / 全文 16 / 融合 8；轨迹能看到两路排名。

**纠偏**：如果它把两路分数直接相加，追加：
> 不允许直接相加余弦相似度与 BM25 分数，必须用 RRF 或先归一化；本项目用 RRF。

---

## 提示词 5 · 证据式回答

```text
只改 app/answer.py 与 app/text.py。实现抽取式回答：
- 对 top-k 块分句；
- 用查询 token 的 IDF 权重计算相关度，叠加问句类型（为什么/怎么/哪些/参数/结论）；
- 过滤表格行、标题行、目标/时间/参会/说明等元信息、习题句；
- 取最多 5 句，同块最多 2 句，每句带 [rank]；
- 输出 Markdown：证据摘要 + 编号列表 + 出处说明；
- 可选 LLM：严格引用，输出无 [n] 则回退。
不要生成没有原文支持的句子。
```

**验收**：`docs/validation.md` 样例 1 与样例 2 的回答与引用一致。

**纠偏**：如果它输出「综上，本文提出……」这类生成式结论，追加：
> 删除生成式结论，只保留原文句子；这是产品的核心约束。

---

## 提示词 6 · PowerContext 记忆

```text
只改 app/memory.py 与 app/main.py 的记忆路由。用 PowerContext 1.4.1 HTTP API：
- POST /v1/scopes 幂等创建 scope；scope_id 存 seekdb app_state；重启校验复用；
- POST /v1/memory/remember（只传 scope_id/kind/text，不要传 description）；
- POST /v1/atomic-memory/list 与 /v1/atomic-memory/search；
- POST /v1/context/prepare，解析 BEGIN_POWERCONTEXT_PREPARED_CONTEXT_V1 里的 items；
- 每次 /api/ask 前 prepare，返回 memories 给前端；失败降级但不阻断问答；
- 概览「继续上次」优先 prepare，未命中回退 list。
所有本机 HTTP 调用 trust_env=False。
```

**验收**：

```bash
# 写入后重启应用，记忆仍在
curl -X POST http://127.0.0.1:8080/api/memories -H "Content-Type: application/json" \
  -d '{"kind":"weakness","text":"薄弱点：RRF 的 k 值影响还没吃透"}'
curl http://127.0.0.1:8080/api/memories
```

**纠偏**：如果它新增 memories 表或前端 localStorage，追加：
> 删除自制记忆存储；记忆只在 PowerContext，seekdb 不建 memories 表。

---

## 提示词 7 · 前端六页

```text
只改 app/static/。做一个「纸张 + 墨」风格的单页应用，六个页面：
概览（继续上次 / 最近问答 / 技术状态）、资料库（拖拽上传 / 列表 / 载入示例 / 重建）、
提问（问题 / 集合过滤 / 回答 / 证据卡片 / 检索轨迹 / 记住这次学习）、
记忆（按类型分组 / 新增 / 搜索 / artifact 引用）、周报（生成 / 预览 / 下载）、
关于（架构 / seekdb 与 PowerContext 分工 / 复现路径）。
要求：原生 JS，无构建步骤；1440px 与 900px 两档响应式；所有用户内容做 HTML 转义。
```

**验收**：`site/assets/` 六张截图与页面一致；控制台无报错。

---

## 提示词 8 · 部署、文档与站点

```text
只改 deploy/、docs/、site/、SUBMISSION.md。产出：
1. docker-compose：powercontext + app 两个服务，卷持久化，健康检查，app 用嵌入式 seekdb；
2. 本地运行说明：Python 3.12、pylibseekdb、PowerContext 1.4.1、端口、数据目录、重置、常见问题；
3. 4 组验证样例：初始数据/输入/步骤/预期/指定技术核对方式；
4. 静态项目网站：项目简介、问题、功能、架构、截图、验证摘要、仓库链接、本地体验入口；
5. 提交清单：网站 URL、仓库、分支、commit、Qoder UID 占位。
```

**验收**：`docker compose config` 通过；`site/index.html` 在无登录状态下可打开；文档中的命令逐条可执行。

---

## 附：调试时可直接使用的提示词

- 「这个报错是 seekdb 的还是 PowerContext 的？先给出区分方法，再改代码。」
- 「不要新增依赖，先用现有 PyMySQL/httpx 解决。」
- 「把这次修复补进 docs/validation.md 的失败排查表。」
- 「检查所有用户输入是否都做了 HTML 转义与长度限制。」
- 「检查所有本机 HTTP 调用是否 trust_env=False。」

## 附：每轮必须跑的验收

```bash
python -m compileall app
curl http://127.0.0.1:8080/api/health
python scripts/query_seekdb.py
python scripts/demo.py
```

四项都通过，再进入下一轮。