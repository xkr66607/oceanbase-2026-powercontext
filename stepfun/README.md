# 步知 StepKnow

**浏览器本地向量化 × seekdb 向量 + 全文混合检索的迷你知识库。**

StepKnow 是「阶跃星辰 × seekdb」2026 生态赛的参赛作品。文本在浏览器内用
BGE-small-zh-v1.5 ONNX 模型完成 embed，向量、原文、字符区间和元数据写入
seekdb；查询向量同样在浏览器内生成，最终由 seekdb 的
`DBMS_HYBRID_SEARCH` 在数据库内部完成 IK 全文 + HNSW 向量的 RRF 融合。
没有云端推理 API，也没有客户端两路结果拼合。

![StepKnow 首页](docs/screenshots/01-home.png)

![seekdb 混合检索结果](docs/screenshots/04-results-section.png)

## 快速开始

### 环境

- Node.js **20.19+**（实测 Node 24.20）
- Chrome / Edge 最新版（WebGPU 可选；不支持时自动降级 WASM）
- Linux 首次运行需要 `libaio`；Ubuntu 24.04+ 只提供 `libaio1t64`，启动器会自动
  创建兼容 symlink。也可以手动安装：
  ```bash
  sudo apt-get install libaio1t64   # Ubuntu 24.04+
  # 或 sudo apt-get install libaio1  # Ubuntu 22.04
  ```
- 首次运行需要网络下载 `@seekdb/js-bindings` 原生库（模型和 WASM 运行时已随仓库提供）。
- Windows x64 同样受 seekdb-js 支持；首次打开数据库时下载 `seekdb.dll` 与
  `seekdb.node`，之后从本地缓存加载。

### 启动

```bash
cd stepfun
npm install
npm run build
npm start
# 打开 http://127.0.0.1:8787
```

开发模式（Vite HMR + API）：

```bash
npm run dev
# UI: http://127.0.0.1:5173
# API: http://127.0.0.1:8787
```

可选的一次性环境检查/原生库预下载：

```bash
npm run setup
```

> 仓库中的 `.npmrc` 设置了 `legacy-peer-deps=true` 与 `ignore-scripts=true`：
> `seekdb@1.4.0` 的 optional peer 元数据使用了 npm 不识别的 `workspace:*`，
> 且应用不需要 `sharp` 的安装脚本。原生 seekdb 库在首次打开数据库时加载。

### 第一次使用

1. 应用会自动创建「我的知识库」（空）。
2. 点击 **载入示例语料**，或拖入 `.txt / .md / .csv / .json / .html` 等文本文件。
3. 文档会在浏览器中切块、向量化，然后写入本机 seekdb；界面会显示每个文件的
   向量化进度、索引刷新耗时和“新内容已可检索”的验证结果。
4. 在顶部输入问题，按 Enter；结果卡片会显示命中的分块、来源、字符区间、
   seekdb 融合分数和耗时拆分。点击标题可查看原文并高亮命中分块。

## 功能对照

| 题目检查项 | 实现 |
| --- | --- |
| 完整流程 | 导入文本 → 浏览器本地 embedding → 写入 seekdb → seekdb 混合检索 → 结果与原文 |
| 本地推理 | Transformers.js + 本地 ONNX 文件；文档和查询向量都在浏览器计算 |
| 模型量化 | INT8（WASM，22.80 MiB）与 FP16（WebGPU，45.30 MiB）；FP32 基线 90.46 MiB |
| 后端与降级 | 自动优先 WebGPU；`requestAdapter` 失败自动降级 WASM；界面明确显示后端/精度/降级原因 |
| seekdb 数据层 | 原文、向量、元数据、知识库/文档/会话状态都在 seekdb |
| 混合检索 | `collection.hybridSearch()` → seekdb `DBMS_HYBRID_SEARCH` + RRF；不拉两路结果到客户端拼合 |
| 状态与刷新 | 增量写入、SHA-256 去重、确定性 chunk ID、每批导入合并一次 `refresh_index()`，再做向量探针验证 |
| 可复现 | 模型随仓库、依赖锁定、原生绑定/模型下载脚本、固定评测集、质量与性能原始数据 |

## 架构

```text
┌────────────────────────────── Browser ──────────────────────────────┐
│ React UI                                                            │
│  ├─ file parsing / character-offset chunking                        │
│  ├─ EmbeddingEngine (Transformers.js)                               │
│  │    WebGPU FP16 → WebGPU INT8 → WASM INT8 (automatic fallback)    │
│  └─ query embedding + result rendering                              │
│             │  localhost only: text + 512-d vectors                 │
└─────────────┼───────────────────────────────────────────────────────┘
              ▼
┌──────────────────────────── Node / Express ─────────────────────────┐
│ seekdb-js embedded client                                           │
│  ├─ stepfun_kbs / stepfun_docs / stepfun_sessions                   │
│  ├─ collection kb_<id> (document + embedding + metadata)            │
│  └─ DBMS_HYBRID_SEARCH(query_string + HNSW, RRF)                    │
└─────────────────────────────────────────────────────────────────────┘
```

- 服务默认只监听 `127.0.0.1`；不会把文本或向量转发到外部。
- `GET /api/health` 可查看 seekdb 版本、模型配置和向量维度。
- 数据目录默认 `stepfun/data/seekdb/`，可通过 `STEPFUN_DATA_DIR` 修改。
- 删除 `data/` 即可重置本地知识库（不可恢复）。

## seekdb 集合与表

每个知识库一个 collection，命名 `kb_<8-24位小写十六进制>`：

```text
collection kb_<id>
  id          VARCHAR primary key   // doc_<sha256> + ":" + chunkIndex
  document    TEXT                  // 分块原文
  embedding   VECTOR(512)           // HNSW, cosine
  metadata    JSON                  // documentId, kbId, chunkIndex, title,
                                    // sourceName, mime, charStart, charEnd, contentHash
```

索引：

```js
new Schema({
  fulltextIndex: new FulltextIndexConfig("ik", { ik_mode: "smart" }),
  vectorIndex: new VectorIndexConfig({
    hnsw: { dimension: 512, distance: "cosine" },
    embeddingFunction: null,
  }),
})
```

关系表：

- `stepfun_kbs`：知识库名称、collection 名、文档/分块计数、模型和 schema 版本。
- `stepfun_docs`：文档级元数据、完整原文 `MEDIUMTEXT`、SHA-256、块数、导入时间。
- `stepfun_sessions`：浏览器会话 ID、当前知识库、最近查询、推理后端。

混合检索调用（服务端）：

```js
await collection.hybridSearch({
  query: { whereDocument: { $contains: keyword }, nResults: 50 },
  knn: { queryEmbeddings: [queryVector], nResults: 50 },
  rank: { rrf: { rankWindowSize: 60, rankConstant: 60 } },
  nResults: 10,
});
```

`query` 和 `knn` 都由 seekdb 执行，RRF 在数据库内部完成；服务端只把
`hybridSearch` 的最终结果返回给前端。

## 模型与量化

- 基座：**BAAI/bge-small-zh-v1.5**（MIT，约 24M 参数，512 维，CLS pooling）
- ONNX 转换：**Xenova/bge-small-zh-v1.5**，revision `75c43b069aac4d136ba6bc1122f995fedcfd2781`
- 随包文件：`public/models/Xenova/bge-small-zh-v1.5/`
- 推理：`@huggingface/transformers@3.7.5` + ONNX Runtime Web；模型和 ORT WASM
  文件都从本机静态目录加载，不使用 CDN。
- 查询侧使用 BGE 推荐指令前缀：
  `为这个句子生成表示以用于检索相关文章：`
- 文档侧输入为 `标题 + "\n" + 分块文本`，输出做 L2 归一化。

| 精度 | 文件 | 字节 | MiB | 相对 FP32 |
| --- | --- | ---: | ---: | ---: |
| FP32 | `model.onnx` | 94,851,877 | 90.46 | 1.000× |
| FP16 | `model_fp16.onnx` | 47,497,427 | 45.30 | 1.997× 更小 |
| INT8 | `model_int8.onnx` | 23,903,394 | 22.80 | **3.968× 更小** |

INT8 为 ONNX Runtime 动态量化（per-channel QInt8，`reduce_range=true`），
随包 `quantize_config.json` 记录了上游量化配置；可用
`python scripts/quantize_model.py` 从 FP32 重新执行动态量化。
FP16 为半精度权重转换产物。为了通过 GitHub REST blob 的大小限制，仓库中的
FP16 文件以 `model_fp16.onnx.part1/2/3` 三段保存；`npm run build` 和
`npm start` 会先运行 `scripts/assemble-model.mjs` 自动重组并校验 SHA-256。
详细体积/质量/性能数据见 [TECHNICAL_NOTE.md](TECHNICAL_NOTE.md)。

## 复现实验

### 单元测试

```bash
npm test
```

### 检索质量（FP32 / FP16 / INT8）

```bash
npm run bench
```

- 固定评测集：`benchmarks/dataset.json`（28 篇文档，16 条中文查询，分级 qrels）
- `scripts/embed-eval.mjs` 在**独立进程**中计算三种精度的向量（避免 ONNX 线程
  与 seekdb 原生线程互相影响）。若缺少 FP32 基线，会从 ModelScope 下载
  90.46 MiB 的 `model.onnx`。
- `scripts/evaluate-quality.mjs` 用精确余弦排序计算 Recall@5、nDCG@10、MRR@10；
  结果写入 `benchmarks/quality-results.json`。
- 生产链路使用同一批向量，经 seekdb HNSW + IK + RRF 检索；端到端检索在浏览器
  测试中验证。

### 浏览器性能

先启动应用，再运行：

```bash
# 10 条查询 × WebGPU / WASM，解析页面真实计时
CHROME_PATH="C:/Program Files/Google/Chrome/Application/chrome.exe" npm run bench:browser

# 批大小 1 / 8 / 16 的同一组 16 段文本
npm run bench:batch
```

脚本使用 `playwright-core`，只驱动本机 Chrome，不下载额外浏览器。结果写入
`benchmarks/browser-latest.json` / `batch-latest.json`；已测数据汇总在
[benchmarks/performance-results.json](benchmarks/performance-results.json)。

### 可复现的固定条件

- 设备：Windows 11，Intel Gen-12LP iGPU，24 逻辑核心
- 浏览器：Chrome 156.0.8078.76
- 服务端：WSL2 Ubuntu，Node 24.20.0，seekdb-js 1.4.0 embedded
- 语料：12 篇 / 13 个分块（内置 sample corpus）
- 索引：IK smart + HNSW cosine
- 查询集：内置 10 条问题，重复 10 次报告 median / P95，首次查询单独报告

## 目录

```text
stepfun/
├─ src/                       React UI、本地 embedding、切块、API client
├─ server/                    Express + seekdb-js 数据层
├─ public/
│  ├─ models/...              INT8 / FP16 ONNX + tokenizer
│  ├─ ort/                    ONNX Runtime Web WASM (JSEP)
│  ├─ sample-corpus.json      一键示例语料
│  └─ TECHNICAL_NOTE.md       技术说明（应用内“打开技术说明”）
├─ scripts/                   启动器、模型下载、量化、质量评测
├─ benchmarks/                固定数据集、质量/性能结果、浏览器基准脚本
├─ tests/                     Node 内置测试
└─ docs/screenshots/          UI 截图
```

## API 摘要

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | seekdb 版本、模型、维度 |
| GET/POST | `/api/kbs` | 列出/创建知识库 |
| PATCH/DELETE | `/api/kbs/:id` | 重命名/删除 |
| GET | `/api/kbs/:id/documents` | 文档列表 |
| POST | `/api/kbs/:id/documents/import` | 批量写入分块 + 向量，刷新并验证索引 |
| GET/DELETE | `/api/kbs/:id/documents/:docId` | 原文/分块、删除文档 |
| POST | `/api/kbs/:id/search` | 服务端接收查询向量，调用 seekdb 混合检索 |
| POST/GET | `/api/sessions/:id` | 保存/恢复当前知识库与最近查询 |

所有 embedding 计算都发生在浏览器；search/import 接口只接收已计算好的向量。

## 已知限制

- 当前只支持文本类文件；PDF/图片 OCR 未纳入基础版本。
- 单用户本地应用，不包含登录、权限与多租户。
- Linux 上 seekdb 原生库使用 `dlopen`，较新的 glibc/Node 组合需要
  `LD_PRELOAD=libseekdb.so`；`scripts/launch.mjs` 会自动处理，并自动为
  `libaio1t64` 建立兼容 symlink。
- 首次运行需要能下载 seekdb 原生绑定；可用 `SEEKDB_BINDINGS_ARCHIVE` 指定
  离线 zip，或先执行 `npm run setup`。
- 浏览器支持 WebGPU 时优先 WebGPU；在本机 Intel iGPU 上，小模型单条查询的
  WASM INT8 延迟反而更低，界面保留“仅 WASM”显式选项，技术说明中如实给出两组数据。

## 许可

代码 MIT。模型 BAAI/bge-small-zh-v1.5 为 MIT；ONNX 权重由 Xenova 转换。