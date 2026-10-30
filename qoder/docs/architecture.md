# 架构与实现

## 1. 总览

```mermaid
flowchart TB
  subgraph Browser[浏览器]
    UI[单页应用 index.html / app.js]
  end

  subgraph App[FastAPI 应用]
    API[路由层 /api/*]
    ING[入库 ingest.py]
    RET[混合检索 retrieval.py]
    ANS[回答 answer.py]
    MEM[记忆 memory.py]
    DIG[周报 digest.py]
  end

  subgraph SDB[seekdb 1.4]
    DOC[(documents)]
    CH[(chunks)]
    VEC[[VECTOR 1024 + HNSW]]
    FTS[[FULLTEXT ngram]]
    QRY[(queries)]
    DF[(term_df / app_state)]
  end

  subgraph PC[PowerContext 1.4.1]
    SCOPE[Scope]
    AM[Atomic Memory]
    PREP[context/prepare]
    PCDB[(SQLite)]
  end

  UI --> API
  API --> ING --> DOC & CH
  CH --- VEC & FTS
  API --> RET --> VEC & FTS & DOC
  API --> ANS
  API --> MEM --> SCOPE & AM & PREP
  API --> DIG --> QRY & AM
  AM --- PCDB
```

## 2. 数据模型（seekdb）

```sql
CREATE TABLE documents (
  id VARCHAR(40) PRIMARY KEY,
  title VARCHAR(255) NOT NULL,
  source_type VARCHAR(16) NOT NULL,      -- pdf / md / txt
  collection VARCHAR(64) NOT NULL,
  tags VARCHAR(255) NOT NULL DEFAULT '',
  summary TEXT,
  file_name VARCHAR(255),
  char_count INT NOT NULL DEFAULT 0,
  chunk_count INT NOT NULL DEFAULT 0,
  content_hash CHAR(64) NOT NULL,
  created_at DATETIME NOT NULL,
  UNIQUE KEY uk_documents_hash (content_hash),
  KEY idx_documents_collection (collection)
);

CREATE TABLE chunks (
  id BIGINT PRIMARY KEY AUTO_INCREMENT,
  doc_id VARCHAR(40) NOT NULL,
  seq INT NOT NULL,
  heading VARCHAR(255),
  content TEXT NOT NULL,
  collection VARCHAR(64) NOT NULL,
  tags VARCHAR(255) NOT NULL DEFAULT '',
  char_count INT NOT NULL DEFAULT 0,
  embedding VECTOR(1024) NOT NULL,
  KEY idx_chunks_doc (doc_id),
  KEY idx_chunks_collection (collection),
  FULLTEXT KEY ft_chunks_content (content) WITH PARSER ngram
);

CREATE VECTOR INDEX vidx_chunks_embedding
  ON chunks(embedding) WITH (distance=cosine, type=hnsw);

CREATE TABLE queries (
  id BIGINT PRIMARY KEY AUTO_INCREMENT,
  question TEXT NOT NULL,
  answer_md LONGTEXT,
  citations LONGTEXT,   -- JSON 字符串
  trace LONGTEXT,       -- JSON 字符串
  collection VARCHAR(64),
  created_at DATETIME NOT NULL
);

CREATE TABLE term_df (token VARCHAR(96) PRIMARY KEY, df INT NOT NULL);
CREATE TABLE app_state (k VARCHAR(64) PRIMARY KEY, v TEXT, updated_at DATETIME);
```

设计说明：

- **不用 JSON 列**：seekdb 的 JSON 支持依版本而定，`citations/trace` 以 UTF-8 文本存储，读取时在应用层解析，兼容性最好。
- **向量与全文同表**：过滤条件可以同时下推到向量查询与全文查询，避免「先全库召回再过滤」。
- **`term_df`**：本地 TF-IDF 的文档频率表。入库/删除后全量重建，保证增量数据下 IDF 一致。
- **`app_state`**：保存 PowerContext 的 `scope_id`，使应用重启后仍指向同一个 scope。

## 3. 入库链路

```mermaid
sequenceDiagram
  participant U as 用户
  participant API as FastAPI
  participant P as 解析器
  participant S as seekdb
  U->>API: 上传 PDF/MD/TXT
  API->>P: pypdf / markdown 解析
  P-->>API: blocks[{heading,text}]
  API->>API: 720 字切块，~100 字重叠
  API->>S: INSERT documents / chunks（先占位零向量）
  API->>S: 全量重算 term_df
  API->>S: 分批 UPDATE chunks.embedding
  API-->>U: 文档信息 + chunk_count
```

- **PDF**：`pypdf` 按页提取文字，`heading = 第 N 页`；扫描件无文字层时返回明确错误。
- **Markdown**：按 `#` 标题切段，保留小节标题作为 `heading`。
- **去重**：`sha256(正文)` 作为 `content_hash`，重复上传返回已有文档。
- **全量重建**：个人知识库规模小（数百到数千块），全量重建 1 秒级，换取 IDF 一致性与实现简单。

## 4. 检索链路

```mermaid
sequenceDiagram
  participant API as FastAPI
  participant S as seekdb
  participant R as retrieval.py
  API->>R: hybrid_search(question, filters)
  R->>S: 向量：ORDER BY COSINE_DISTANCE(embedding, q) LIMIT 24
  R->>S: 全文：MATCH(content) AGAINST(q) LIMIT 24
  R->>S: 两路均带 collection/tags/doc_id 过滤
  S-->>R: 两路候选（含排名与分数）
  R->>R: RRF k=60 + 小节命中 + 习题惩罚 + 最佳句相关度
  R-->>API: fused top-k + trace（两路排名、耗时、过滤条件）
```

- **向量**：默认 1024 维 signed-hashing TF-IDF（中文词 + 字 bigram），L2 归一化，余弦距离；配置 `EMBEDDING_API_*` 后切换为语义向量，维度仍为 1024。
- **全文**：seekdb 的 ngram 解析器（token size=2），中文无需 `jieba` 落库；查询失败或无命中时降级为 `LIKE` 关键词兜底，轨迹标记 `keyword-fallback`。
- **RRF**：`Σ 1/(60+rank_i)`，只用排名，不需要把余弦分数和 BM25 分数归一化。
- **轻量重排**：`final = RRF + 小节命中(≤0.02) − 习题惩罚(0.006) + 0.024×最佳句相关度`。目的只是把「结论/公式/做法」类小节排到「实验目的/参会与目标/复习题」前面，不改变检索的可解释性；轨迹里同时保留 `rrf` 与 `final`。

## 5. 回答链路

1. 对 fused top-k 的每个块分句（按 `。！？；` 与换行）。
2. 用查询 token 的 IDF 权重计算每句相关度，叠加问句类型特征：
   - 为什么 → 「因为 / 是为了 / 防止 / 原因」；
   - 怎么/如何 → 「通过 / 方法 / 步骤 / 采用」；
   - 参数/选型 → 「建议 / 默认 / 定为 / 选择」；
   - 结论/决定 → 「结论 / 采用 / 确定」。
3. 过滤表格行、标题行、元信息行（目标、时间、参会、说明）与习题句。
4. 取最多 5 句，同一块最多 2 句，每句带 `[rank]` 引用编号；引用元数据来自 fused 结果。
5. 可选 LLM：严格引用提示词 + 输出校验（必须含 `[n]`），失败自动回退。

> 设计取舍：不追求「一段流畅的生成式结论」，而是保证「每句话都能点回原文」。在复习/科研场景里，可核对性比流畅度更重要。

## 6. 记忆链路

```mermaid
sequenceDiagram
  participant UI as 前端
  participant API as FastAPI
  participant PC as PowerContext
  UI->>API: POST /api/memories {kind, text}
  API->>PC: POST /v1/memory/remember
  PC-->>API: artifact_ref (family/id@revision)
  API-->>UI: 记录（含 artifact_id）

  UI->>API: POST /api/ask
  API->>PC: POST /v1/context/prepare {query, max_bytes=3500}
  PC-->>API: PreparedContext（带 citation 的 items）
  API->>API: 记忆参与回答提示与「记忆」标签
  API->>API: 写入 queries（seekdb）
```

- **scope**：首次启动创建，`idempotency_key = suyuan-{hostname}-{database}`；scope_id 存在 seekdb `app_state`，重启后校验并复用。
- **kind**：`topic / preference / weakness / progress / open_question / note`，写入时由应用限定，读取时映射中文标签。
- **概览的「继续上次」**：优先 `context/prepare`；未命中时回退到 `atomic-memory/list` 的最近记忆，并在页面标注「本次 prepare 未命中时，展示最近写入的记忆」。
- **记忆提示**：回答末尾只对 `weakness/preference/topic` 且词面重合 ≥3 的记忆给出提示，避免把无关进度强行关联。

## 7. 技术分工

| 能力 | seekdb | PowerContext |
| --- | --- | --- |
| 文档/块持久化 | ✅ `documents/chunks` | — |
| 向量索引 | ✅ HNSW `VECTOR INDEX` | — |
| 中文全文 | ✅ ngram `FULLTEXT` | — |
| 结构化过滤 | ✅ B-tree + WHERE 下推 | — |
| 问答历史 | ✅ `queries` | — |
| 长期记忆 | — | ✅ Atomic Memory（revision + state） |
| 上下文预算 | — | ✅ `PreparedContext`（max_bytes） |
| 记忆检索 | — | ✅ FTS / 混合检索 |
| 跨会话复用 | — | ✅ scope + prepare |

## 8. 性能与容量

实测环境：Windows 11、i7、32 GB、Python 3.13、嵌入式 seekdb。

| 指标 | 数值 |
| --- | --- |
| 8 篇资料入库 + 42 块重建索引 | ~10 s |
| 向量通道 24 候选 | 10–40 ms（冷启动可达 400 ms） |
| 全文通道 24 候选 | 5–15 ms |
| RRF + 重排 | <1 ms |
| PowerContext prepare | 0.3–1.7 s（波动较大） |
| 端到端问答 | 0.5–2.0 s |

容量边界：单机嵌入式适合 ≤ 10 万块；更大规模建议 `SEEKDB_MODE=server` 并调大 HNSW 参数。当前 `VECTOR(1024)` 与 `FULLTEXT` 均随块数线性增长。

## 9. 已知限制

1. 默认向量是字面/术语级 TF-IDF，同义改写能力弱；这是「离线可跑」的代价，已提供语义 embedding 开关。
2. 抽取式回答不会综合多篇文献下结论；它的定位是「证据检索 + 阅读辅助」。
3. ngram 全文索引体积偏大；示例规模无感，5 万块级别需要评估存储。
4. 单进程嵌入式 seekdb 不支持多实例并发写同一目录；生产部署请用 server 模式。
5. 记忆的「相关性」依赖 PowerContext 的检索与应用的词面重合规则，跨语言记忆（中英混写）效果会下降。