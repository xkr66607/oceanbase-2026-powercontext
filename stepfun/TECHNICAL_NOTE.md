# StepKnow 技术说明

**赛题：端侧 AI 推理性能优化与 seekdb 混合检索**  
**作品：步知 StepKnow — 浏览器本地向量化 + seekdb 向量/全文混合检索迷你知识库**

## 1. 系统与数据流

```text
文本文件 ──浏览器：解析/按字符切块/生成 512 维向量──┐
                                                     ▼
                                         Node (127.0.0.1) + seekdb-js embedded
                                         ├─ stepfun_kbs / stepfun_docs / stepfun_sessions
                                         └─ collection kb_<id>: document + embedding + metadata
                                                     │
查询 ──浏览器：BGE 查询向量──► POST /api/kbs/:id/search ──► DBMS_HYBRID_SEARCH
                                                     │
                                                     ▼
                                      seekdb 内部：IK 全文 + HNSW cosine → RRF
                                                     │
                                        最终排序结果 + 原文/字符区间
```

- 文档与查询的 embedding **全部在浏览器内**计算；服务端只接收向量、原文和检索参数。
- `seekdb-js` 以嵌入式模式运行，数据目录默认 `stepfun/data/seekdb/`；服务只监听 `127.0.0.1`。
- 无云端推理 API、无预计算向量回放、无客户端两路结果拼合。

## 2. 模型、量化与质量

**模型**：BAAI/bge-small-zh-v1.5（MIT，约 24M 参数，512 维，CLS pooling）。  
**ONNX 版本**：Xenova/bge-small-zh-v1.5，revision `75c43b069aac4d136ba6bc1122f995fedcfd2781`，ONNX Runtime 权重随仓库分发。  
**运行时**：`@huggingface/transformers@3.7.5` + ONNX Runtime Web；模型、tokenizer 和 ORT WASM 均从本机 `public/` 加载。  
**查询指令**：`为这个句子生成表示以用于检索相关文章：`；文档输入为 `标题 + 换行 + 分块`，输出 L2 归一化。

### 2.1 体积与压缩比（同一口径，按文件字节）

| 精度 | 文件 | 字节 | MiB | 压缩比（FP32 / 当前） |
| --- | --- | ---: | ---: | ---: |
| FP32 基线 | `model.onnx` | 94,851,877 | 90.46 | 1.000× |
| FP16 | `model_fp16.onnx` | 47,497,427 | 45.30 | 1.997× |
| INT8 | `model_int8.onnx` | 23,903,394 | 22.80 | **3.968×** |

INT8 为 ONNX Runtime 动态量化，per-channel、`reduce_range=true`、QInt8（见随包
`quantize_config.json`）；FP16 为半精度权重转换。另附
`scripts/quantize_model.py` 用于从 FP32 重做动态量化。

### 2.2 检索质量（同一评测集）

评测集 `benchmarks/dataset.json`：12 篇领域文档 + 16 篇干扰文档（共 28 篇），16 条中文查询，
人工分级 qrels（2 = 高度相关，1 = 部分相关）。三种精度使用完全相同的
tokenizer、查询指令和 512 维归一化向量；用精确余弦排序计算指标，以隔离
量化影响（生产链路使用同一向量经 seekdb HNSW + IK + RRF 检索）。

| 精度 | Recall@5 | nDCG@10 | MRR@10 | 相对 FP32 |
| --- | ---: | ---: | ---: | --- |
| FP32 | 0.9375 | 0.9169 | 0.9152 | — |
| FP16 | 0.9375 | 0.9169 | 0.9152 | 0 / 0 / 0 |
| INT8 | 0.9375 | 0.9112 | 0.9048 | 0 / −0.0057 / −0.0104 |

INT8 的 Recall@5 不变，nDCG@10 下降 0.57 个百分点、MRR 下降 1.04 个百分点；
差异集中在一条排序边界（两个相关文档的先后顺序），没有丢失相关文档。
原始结果：`benchmarks/quality-results.json`。

## 3. 端侧运行、后端选择与降级

Transformers.js 显式选择 `device` 和 `dtype`：

1. `navigator.gpu.requestAdapter()` 探测 WebGPU；
2. 成功 → **WebGPU · FP16**（batch 16）；
3. 失败 → 尝试 WebGPU · INT8；
4. 仍失败 → **WASM · INT8**（batch 8）。

界面右上角常驻显示实际后端、精度、加载耗时；诊断弹窗显示适配器、fallback
原因和降级路径。提供“自动 / 强制 WebGPU / 仅 WASM”切换。用
`--disable-gpu --disable-features=WebGPU,Vulkan` 启动 Chrome 验证降级：
badge 为 `WASM · INT8`，提示“未找到可用的 WebGPU 适配器”，检索流程正常。

## 4. seekdb 存储与混合检索

**Collection 结构**：`id`（`documentId:chunkIndex`）、`document`（分块原文）、
`embedding`（512 维）、`metadata`（documentId、kbId、chunkIndex、title、
sourceName、mime、charStart、charEnd、contentHash）。

**索引**：`FulltextIndexConfig("ik", { ik_mode: "smart" })` +
`VectorIndexConfig({ hnsw: { dimension: 512, distance: "cosine" }, embeddingFunction: null })`。

**数据库内融合**：服务端调用
`collection.hybridSearch({ query: { whereDocument: { $contains: keyword } },
knn: { queryEmbeddings: [queryVector] }, rank: { rrf: { rankWindowSize: 60,
rankConstant: 60 } }, nResults: 10 })`。seekdb-js 使用
`DBMS_HYBRID_SEARCH` 生成并执行 SQL；全文与向量候选、RRF 排序都在 seekdb 内完成，
应用不获取两路列表自行融合。

**增量与刷新**：同一文档的 chunk 使用确定性 ID；导入前按 SHA-256 去重；同一批
文件在服务端一次 `importDocuments` 中合并写入，只调用一次
`collection.refresh_index()`，随后用首块向量做一次 `query()` 探针，确认新内容
可见。删除文档后同样刷新。批次上限 20 文档/400 块，避免单次 SQL 过大。

**状态**：`stepfun_kbs` 保存 collection 与计数；`stepfun_docs` 保存文档级原文和
hash；`stepfun_sessions` 保存浏览器 sessionId、当前知识库、最近查询与推理后端。
浏览器 localStorage 只保存 sessionId、当前知识库 ID 和 UI 偏好；服务端 session
用于恢复。

## 5. 性能实测

固定条件：Windows 11、Intel Gen-12LP iGPU、24 逻辑核心、Chrome 156.0.8078.76；
服务端 WSL2 Ubuntu + Node 24.20.0 + seekdb 1.4.0 embedded；语料 12 篇/13 块；
查询集 10 条，重复 10 次；每次均重新计算查询向量。表中为 **median / P95**，
首次查询单独列出。

| 配置 | 模型加载（首次 / 热） | 查询向量化 | seekdb 检索 | 查询 E2E | 首次查询 E2E |
| --- | ---: | ---: | ---: | ---: | ---: |
| WebGPU · FP16 | 1.83–1.94 s / 0.83 s | 26 / 152 ms | 4 / 83 ms | 80.5 / 287 ms | 287 ms |
| WASM · INT8 | 2.26 s / 0.30 s | 7 / 9 ms | 4 / 5 ms | 59.5 / 63 ms | 60 ms |

- WebGPU 的首次查询包含 shader 编译，P95 被首个样本拉高；热查询中位 80.5 ms。
- 本机 iGPU 上 WASM INT8 的单条查询更快；WebGPU 的优势在批量（见下）。自动模式
  仍按要求优先 WebGPU，并提供“仅 WASM”让用户按设备选择。
- 13 块示例导入：WebGPU 向量化 814 ms、刷新 912 ms；WASM 向量化 716 ms、
  刷新 603 ms；两端均显示“新内容已可检索”。

**批处理（同一组 16 段文本，应用内实测）**

| 后端 | batch=1 | batch=8 | batch=16 | 结论 |
| --- | ---: | ---: | ---: | --- |
| WebGPU FP16 | 3.25 s / 5 段/秒 | 468 ms / 34 段/秒 | **274 ms / 58 段/秒** | 16 为最优，约 11.6× 吞吐 |
| WASM INT8 | 135 ms / 119 段/秒 | **91 ms / 176 段/秒** | 94 ms / 170 段/秒 | 8 为最优，约 1.48× 吞吐 |

重复运行 batch=1 为 2.69–3.25 s，batch=16 为 270–274 ms；结论不变。
应用对 WebGPU 使用 batch 16、对 WASM 使用 batch 8。

**索引刷新合并**（6 篇文档，同一批 vs 逐篇导入）

| 策略 | 墙钟时间 | `refresh_index` 总耗时 | 刷新次数 |
| --- | ---: | ---: | ---: |
| 一次批量导入 | 587 ms | 407.8 ms | 1 |
| 每篇单独导入 | 2,298 ms | 2,105 ms | 6 |

批量合并使墙钟时间降至 1/3.91，索引刷新总耗时降至 1/5.16。

## 6. 复现

```bash
cd stepfun
npm install
npm run build
npm start                 # http://127.0.0.1:8787

npm test                  # 数据/清洗/质量报告测试
npm run bench             # FP32/FP16/INT8 检索质量（独立进程，写 quality-results.json）
npm run bench:browser     # 10 条查询 × WebGPU/WASM（需先启动应用与 Chrome）
npm run bench:batch       # 应用内 batch 1/8/16 基准
```

模型文件已随仓库提供；FP32 基线在 `npm run bench` 首次运行时从 ModelScope
下载，仅用于量化对比，不参与应用运行。完整原始数据见
`benchmarks/performance-results.json`、`benchmarks/quality-results.json` 和
`benchmarks/dataset.json`。

**边界**：文本类文件、单用户本地应用；不包含图像 OCR、登录/多租户。浏览器端
只缓存模型和 UI 偏好，知识库数据以 seekdb 为准。Linux 首次运行若发行版仅提供
`libaio1t64`，启动器会自动建立 `libaio.so.1` 兼容链接，并以
`LD_PRELOAD=libseekdb.so` 规避新版 glibc 的静态 TLS 限制。

截图：`docs/screenshots/01-home.png`、`03-results.png`、`05-source-modal.png`、
`06-diagnostics.png`、`07-batch-bench.png`。