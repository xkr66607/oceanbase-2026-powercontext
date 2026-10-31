# M2-A — SeekDB 真实验证证据

- **阶段状态：PASS**
- 运行日期：2026-10-31（Asia/Shanghai）
- 证据 schema：`minimax.m2a.seekdb-trace.v1`
- 原始运行：`2026-10-31T04:20:19Z` → `2026-10-31T04:20:20Z`（初次）
- 复核运行：`2026-10-31T04:42:13Z` → `2026-10-31T04:42:14Z`（修复 trace 持久化后重跑）
- 数据库：`minimax_m2`
- 数据目录：`minimax/.data/seekdb_m2`（Windows 嵌入式 `pylibseekdb`）
- 机器可读证据：[m2a_seekdb_run.json](m2a_seekdb_run.json)
- 复核时的只读查询结果：[m2a_live_state.json](m2a_live_state.json)
- 全量 102 条实际 SQL：[m2a_sql_log.txt](m2a_sql_log.txt)
- 关键 SQL 摘录：[m2a_sql_key.sql](m2a_sql_key.sql)

## 1. 环境与独立部署

| 项目 | 实际值 |
|---|---|
| 操作系统 | Windows 11 `10.0.22621-SP0` |
| Python | `3.12.9`，独立 venv：`minimax/.venv-seekdb/` |
| SeekDB 客户端 | `pylibseekdb==1.4.0.post2` |
| 数据库版本查询 | `5.7.25-OceanBase seekdb-v1.4.0.0` |
| 数据库名 | `minimax_m2` |
| 数据目录 | `D:\OceanBase-2026\powercontext-minimax\minimax\.data\seekdb_m2` |
| 向量维度 | `1024` |
| 向量索引 | `HNSW` + `COSINE` |
| 全文索引 | `FULLTEXT ... WITH PARSER ngram` |
| 基线 commit | `52f5f60f08cf7eeda54abcb63cd60d0ca14a2816` |

这是 `minimax/` 工作树内的**独立** SeekDB 实例；没有启动、停止或修改 VM 上已有的 PowerContext/Docker 服务。Windows 侧没有 Docker/OceanBase 镜像，因此使用官方 `pylibseekdb` 嵌入式部署，而不是另起一个会与现有服务冲突的容器。

### 时序说明（重要）

初次 M2-A 运行已经得到全部 10 项 `true` 断言。复核时发现一个真实的持久化缺陷：`record_trace()` 只执行了 SQL，没有显式 `commit()`；连接关闭后，最后一条 `m2a-v2-retrieval` trace 没有被保留，而更早的 v1 trace 因后续 `begin()` 被隐式提交。修复方式是让 `record_trace()` 在写入后显式 `commit()`；随后用 `--reset` 重跑本证据脚本，10 项断言仍全部通过，两条 trace 均能在**新进程**中读回。

因此：

- 当前 [m2a_seekdb_run.json](m2a_seekdb_run.json) 是复核运行；其中代码证据的哈希是 **M2-C 修改后的** `cfe12e3a…`。
- M2-C 实际使用的**改前**快照（`23fa4a7e…`）保存在 [m2c_context_bundle.json](m2c_context_bundle.json)；该 bundle 是在旧索引仍然有效时只读重建的。
- 这个缺陷和修复都记录在 [M2_EXECUTION_LOG.md](M2_EXECUTION_LOG.md)。

## 2. 工程资料来源、`source_id`、`version`、`content_hash`

| 资料 | `source_id` | version | 状态 | 字节数 | 文件 SHA256 | 数据库 `content_hash` |
|---|---|---:|---|---:|---|---|
| 规格 v1 | `spec:forecast-cost` | 1 | `superseded`（v2 导入后） | 1716 | `1F9E2FE2D8019B655F2E696619B09A61BA2AF8A50A422C644171295EC639FA0A` | `9adb628d05af383fa4403d972a219f741b1bdf326be6b8764af6a051ec6a526a` |
| 规格 v2 | `spec:forecast-cost` | 2 | `active` | 3834 | `25AED103375A1664D0F811906537681CB1F556A096009C33B27FE8A1A85630B6` | `b9aa583d4d9d203c06ccd78aec86f51278d18a0c15ed78444a752565769abf86` |
| 目标代码（M2-C 前） | `code:metrics` | — | 证据快照 | 7303 | `23fa4a7e007630a597a099827fcf51bed54c8c4395928fc9b4c228ad732584f9` | 同左 |
| 目标代码（当前） | `code:metrics` | — | 当前复核索引 | 10873 | `cfe12e3a4745165a191bca54c5dd98da6f711956a92ac721fb5a3fe8adab8c8d` | 同左 |
| 目标测试 | `test:forecast-cost` | — | 证据快照 | 2834 | `094cc34ac86d191f54f25796b2b9e2057754244b1d79d7716ae614ff707eeb45` | 同左 |
| 回归测试 | `test:metrics-existing` | — | 证据快照 | 2853 | `910f6ed7eeecfe380ad171c4decd59c81be9ff9cf93149dca6e7701cdaa68b43` | 同左 |

**哈希口径说明：** `mm_spec_versions.content_hash` 是解析后 **Markdown body**（去掉 YAML front matter）的 SHA-256，由 `SeekDBAdapter.replace_active()` 的 `_sha256(document.content)` 计算；文件级 SHA-256 是完整 `.md` 文件字节的哈希。两者都在表中列出，不能混用。v1/v2 的文件 SHA256 也与 MiniMax 最终消息里引用的 `1F9E…` / `25AED…` 一致。代码/测试 evidence 的 `content_hash` 则是完整源文件字节的 SHA-256（`m2a_seekdb_ingest.py` 直接哈希全文）。

所有来源都带有真实路径和 commit：

```text
minimax/specs/v1/forecast-cost.md
minimax/specs/v2/forecast-cost.md
minimax/examples/target_project/src/metrics.mjs
minimax/examples/target_project/tests/forecast-cost.test.mjs
minimax/examples/target_project/tests/metrics.test.mjs
commit_sha = 52f5f60f08cf7eeda54abcb63cd60d0ca14a2816
```

## 3. 实际 DDL 与索引

以下 SQL 来自 [m2a_sql_log.txt](m2a_sql_log.txt)，不是事后手写伪 SQL。

```sql
CREATE TABLE IF NOT EXISTS mm_spec_sources (
  source_id VARCHAR(160) NOT NULL,
  active_version INT NOT NULL,
  title VARCHAR(512) NOT NULL,
  updated_at VARCHAR(40) NOT NULL,
  PRIMARY KEY (source_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS mm_spec_versions (
  source_id VARCHAR(160) NOT NULL,
  version INT NOT NULL,
  status VARCHAR(24) NOT NULL,
  title VARCHAR(512) NOT NULL,
  content MEDIUMTEXT NOT NULL,
  content_hash CHAR(64) NOT NULL,
  path VARCHAR(1024) NOT NULL,
  commit_sha VARCHAR(80) NOT NULL DEFAULT '',
  created_at VARCHAR(40) NOT NULL,
  PRIMARY KEY (source_id, version),
  KEY idx_spec_status (source_id, status)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS mm_spec_chunks (
  chunk_id VARCHAR(200) NOT NULL,
  source_id VARCHAR(160) NOT NULL,
  version INT NOT NULL,
  seq INT NOT NULL,
  heading VARCHAR(512) NOT NULL,
  content MEDIUMTEXT NOT NULL,
  content_hash CHAR(64) NOT NULL,
  is_current TINYINT NOT NULL DEFAULT 1,
  embedding VECTOR(1024) NOT NULL,
  created_at VARCHAR(40) NOT NULL,
  PRIMARY KEY (chunk_id),
  KEY idx_chunk_active (source_id, version, is_current),
  FULLTEXT KEY ft_chunk_content (content) WITH PARSER ngram
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS mm_evidence (
  evidence_id VARCHAR(220) NOT NULL,
  source_type VARCHAR(16) NOT NULL,
  source_id VARCHAR(160) NOT NULL,
  path VARCHAR(1024) NOT NULL,
  title VARCHAR(512) NOT NULL DEFAULT '',
  line_start INT NULL,
  line_end INT NULL,
  source_version VARCHAR(80) NULL,
  commit_sha VARCHAR(80) NULL,
  content_hash CHAR(64) NOT NULL,
  excerpt MEDIUMTEXT NOT NULL,
  embedding VECTOR(1024) NOT NULL,
  indexed_at VARCHAR(40) NOT NULL,
  PRIMARY KEY (evidence_id),
  KEY idx_evidence_type (source_type, source_id),
  FULLTEXT KEY ft_evidence_excerpt (excerpt) WITH PARSER ngram
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS mm_retrieval_trace (
  trace_id VARCHAR(160) NOT NULL,
  trace_type VARCHAR(32) NOT NULL,
  query_text MEDIUMTEXT NOT NULL,
  sql_text MEDIUMTEXT NOT NULL,
  result_json MEDIUMTEXT NOT NULL,
  created_at VARCHAR(40) NOT NULL,
  PRIMARY KEY (trace_id)
) ENGINE=InnoDB;

CREATE VECTOR INDEX `vec_chunk_embedding`
  ON `mm_spec_chunks` (`embedding`)
  WITH (type=hnsw, distance=cosine);

CREATE VECTOR INDEX `vec_evidence_embedding`
  ON `mm_evidence` (`embedding`)
  WITH (type=hnsw, distance=cosine);
```

`SHOW INDEX` 的实际结果（复核查询）：

| 表 | 索引 | 类型 | 列 |
|---|---|---|---|
| `mm_spec_chunks` | `PRIMARY` | BTREE | `chunk_id` |
| `mm_spec_chunks` | `idx_chunk_active` | BTREE | `source_id, version, is_current` |
| `mm_spec_chunks` | `ft_chunk_content` | FULLTEXT | `content` |
| `mm_spec_chunks` | `vec_chunk_embedding` | VECTOR | `embedding` |
| `mm_evidence` | `PRIMARY` | BTREE | `evidence_id` |
| `mm_evidence` | `idx_evidence_type` | BTREE | `source_type, source_id` |
| `mm_evidence` | `ft_evidence_excerpt` | FULLTEXT | `excerpt` |
| `mm_evidence` | `vec_evidence_embedding` | VECTOR | `embedding` |

## 4. 空状态

在导入任何 v1/v2 之前，实际执行：

```sql
SELECT COUNT(*) FROM mm_spec_versions;
SELECT COUNT(*) FROM mm_evidence;
```

实际结果：

```json
{
  "spec_versions": [[0]],
  "evidence": [[0]]
}
```

`empty_before_import = true`。

## 5. v1 导入与检索

### 5.1 实际写入

```sql
INSERT INTO mm_spec_sources
  (source_id, active_version, title, updated_at)
VALUES
  ('spec:forecast-cost', 1,
   'Forecast agent-call cost for planned calls',
   '2026-10-31T04:42:13+00:00')
ON DUPLICATE KEY UPDATE
  active_version=VALUES(active_version),
  title=VALUES(title),
  updated_at=VALUES(updated_at);

INSERT INTO mm_spec_versions
  (source_id, version, status, title, content, content_hash, path, commit_sha, created_at)
VALUES
  ('spec:forecast-cost', 1, 'active',
   'Forecast agent-call cost for planned calls',
   '<v1 markdown content>',
   '9adb628d05af383fa4403d972a219f741b1bdf326be6b8764af6a051ec6a526a',
   'D:\OceanBase-2026\powercontext-minimax\minimax\specs\v1\forecast-cost.md',
   '',
   '2026-10-31T04:42:13+00:00');
```

v1 被切成 5 个 chunk（`c00`–`c04`），逐条写入 `mm_spec_chunks`。完整带真实 1024 维向量的 INSERT 在 [m2a_sql_log.txt](m2a_sql_log.txt) 第 045–050 条；这里只折叠了长向量字面量。

### 5.2 实际检索 SQL

```sql
SELECT chunk_id, source_id, version, seq, heading, content, is_current,
       COSINE_DISTANCE(embedding, '<1024-dim query embedding>') AS distance
FROM mm_spec_chunks
WHERE source_id = 'spec:forecast-cost'
  AND version = 1
ORDER BY distance ASC
LIMIT 3;
```

查询向量是由 `deterministic_embedding(query)` 生成的 1024 维向量；`query = "PARTIAL incomplete coverage numeric value observed rows forecast"`。完整向量字面量见 SQL log 第 052 条。

### 5.3 实际结果

| chunk_id | version | heading | is_current | distance |
|---|---:|---|---:|---:|
| `spec:forecast-cost:v1:c02` | 1 | Requirements | 1 | `0.7209247898228623` |
| `spec:forecast-cost:v1:c04` | 1 | Acceptance examples | 1 | `0.7427183159635944` |
| `spec:forecast-cost:v1:c00` | 1 | Overview | 1 | `0.7534431668188075` |

当时 `active_version = 1`，`returned_versions = [1]`。写入 trace：

```sql
INSERT INTO mm_retrieval_trace
  (trace_id, trace_type, query_text, sql_text, result_json, created_at)
VALUES
  ('m2a-v1-retrieval', 'spec_retrieval',
   'PARTIAL incomplete coverage numeric value observed rows forecast',
   '<actual SQL>', '<actual result JSON>',
   '2026-10-31T04:42:14+00:00');
```

## 6. v2 导入与事务式替换

### 6.1 实际替换 SQL

```sql
UPDATE mm_spec_versions
SET status = 'superseded'
WHERE source_id = 'spec:forecast-cost' AND status = 'active';

UPDATE mm_spec_chunks
SET is_current = 0
WHERE source_id = 'spec:forecast-cost';

INSERT INTO mm_spec_sources
  (source_id, active_version, title, updated_at)
VALUES
  ('spec:forecast-cost', 2,
   'Forecast agent-call cost for planned calls',
   '2026-10-31T04:42:14+00:00')
ON DUPLICATE KEY UPDATE
  active_version=VALUES(active_version),
  title=VALUES(title),
  updated_at=VALUES(updated_at);
```

随后写入 v2 的 `mm_spec_versions` 行（`status='active'`，hash `b9aa583d…`，6 个 chunk）。这些语句由 `SpecIngestionService.replace_active()` 在同一个事务中执行，成功后才提交；v1 仍保留为可审计历史，但不再是 active。

### 6.2 实际状态

```text
active_version = 2
versions = [(2, 'active'), (1, 'superseded')]

v1 chunks: 5 个，is_current = 0
v2 chunks: 6 个，is_current = 1
```

复核查询 `m2a_live_state.json`：

```json
{
  "active_source": [["spec:forecast-cost", 2, "Forecast agent-call cost for planned calls", "..."]],
  "spec_versions": [
    ["spec:forecast-cost", 1, "superseded", "9adb628d...", "...v1...", "..."],
    ["spec:forecast-cost", 2, "active", "b9aa583d...", "...v2...", "..."]
  ],
  "chunk_counts": [[1, 0, 5], [2, 1, 6]]
}
```

### 6.3 更新后检索

```sql
SELECT chunk_id, source_id, version, seq, heading, content, is_current,
       COSINE_DISTANCE(embedding, '<1024-dim query embedding>') AS distance
FROM mm_spec_chunks
WHERE source_id = 'spec:forecast-cost'
  AND version = 2
ORDER BY distance ASC
LIMIT 3;
```

`query = "PARTIAL incomplete coverage value null lowerBound planned calls"`。

实际 SQL 使用 `version` 过滤，没有额外的 `is_current` 条件；v2 的 6 个 chunk 在此时全部是 current，因此结果只可能来自 v2。

实际结果：

| chunk_id | version | heading | is_current | distance |
|---|---:|---|---:|---:|
| `spec:forecast-cost:v2:c01` | 2 | Change from v1 | 1 | `0.48705268060533036` |
| `spec:forecast-cost:v2:c02` | 2 | Requirements | 1 | `0.5013161005158402` |
| `spec:forecast-cost:v2:c04` | 2 | Acceptance examples | 1 | `0.5085761850223574` |

`returned_versions = [2]`。结果中没有 v1 chunk；v1 只保留在历史表中，不会被当成当前规格返回。

## 7. 代码 / 测试证据索引

实际检索：

```sql
SELECT source_id, source_type, path, title, line_start, line_end,
       source_version, commit_sha, excerpt,
       COSINE_DISTANCE(embedding, '<1024-dim query embedding>') AS distance
FROM mm_evidence
WHERE source_type = 'code'
ORDER BY distance
LIMIT 1;
```

以及同表的 `source_type = 'test'` 查询。实际结果：

| source_type | source_id | path | line range | content_hash | distance |
|---|---|---|---|---:|---:|---:|
| code | `code:metrics` | `minimax/examples/target_project/src/metrics.mjs` | 15–58 | `cfe12e3a4745165a191bca54c5dd98da6f711956a92ac721fb5a3fe8adab8c8d` | 0.7598178661303823 |
| test | `test:forecast-cost` | `minimax/examples/target_project/tests/forecast-cost.test.mjs` | 26–81 | `094cc34ac86d191f54f25796b2b9e2057754244b1d79d7716ae614ff707eeb45` | 0.7298666399796815 |
| test | `test:metrics-existing` | `minimax/examples/target_project/tests/metrics.test.mjs` | 1–92 | `910f6ed7eeecfe380ad171c4decd59c81be9ff9cf93149dca6e7701cdaa68b43` | 0.7787591981148239 |

`code_evidence_found = true`，`test_evidence_found = true`。

## 8. 检索 trace 与持久化复核

实际 trace 查询：

```sql
SELECT trace_id, trace_type, query_text, created_at
FROM mm_retrieval_trace
ORDER BY created_at;
```

复核结果（在新进程中从磁盘读回）：

| trace_id | trace_type | query_text | created_at |
|---|---|---|---|
| `m2a-v1-retrieval` | `spec_retrieval` | PARTIAL incomplete coverage numeric value observed rows forecast | `2026-10-31T04:42:14+00:00` |
| `m2a-v2-retrieval` | `spec_retrieval` | PARTIAL incomplete coverage value null lowerBound planned calls | `2026-10-31T04:42:14+00:00` |

两条 trace 的 `sql_text` 和 `result_json` 都保存了真实 SQL 与检索结果，而不是只有 query 字符串。`result_json` 可在 [m2a_seekdb_run.json](m2a_seekdb_run.json) 的 `steps[1].rows` / `steps[2].rows` 中逐项核对。

## 9. 断言汇总

来自 [m2a_seekdb_run.json](m2a_seekdb_run.json) 的 `assertions`：

| 断言 | 结果 |
|---|---|
| `empty_before_import` | `true` |
| `v1_active_after_v1` | `true` |
| `v2_active_after_v2` | `true` |
| `v2_only_returned` | `true` |
| `v1_chunks_superseded` | `true` |
| `v2_chunks_current` | `true` |
| `v1_status_superseded` | `true` |
| `v2_status_active` | `true` |
| `code_evidence_found` | `true` |
| `test_evidence_found` | `true` |

10/10 为 `true`。SQL log 共 102 条，退出码 0。

## 10. 复现命令

```powershell
cd D:\OceanBase-2026\powercontext-minimax\minimax
.\.venv-seekdb\Scripts\python.exe -B scripts\m2a_seekdb_ingest.py --reset
```

该命令只重置并重建 `minimax/.data/seekdb_m2` 下的独立数据库，不会触碰其他 worktree、`qoder/`、`gaode/`、`dify/`、`stepfun/` 或 PowerContext 源码。

## 结论

**PASS。** SeekDB 实际完成了建库、建表、`VECTOR(1024)`/`FULLTEXT`/`VECTOR INDEX` 建索引、v1 导入、v2 导入与 active 切换、v1/v2 检索、代码/测试索引、检索 trace 持久化；查询结果来自真实 SQL，而不是内存模拟。唯一需要保留说明的是：v1 内容仍保存在库内作为 `superseded` 历史，但它不再是 active，也不出现在 v2 检索结果中。