# 验证样例（Validation）

所有样例都在本地嵌入式 seekdb 1.4.0.0 + PowerContext 1.4.1 上实际跑通。命令默认在 `qoder/` 目录执行，服务地址 `http://127.0.0.1:8080`。

**初始数据**：执行 `python -m app.cli seed`（或首次启动时 `AUTO_SEED=true`）后，资料库为 8 篇示例资料 / 42 个证据块。示例资料均为原创内容，见 `sample-data/manifest.json`。

**通用核对工具**：

```bash
# 读取运行中应用的 seekdb 端口并直连查询（证明数据在 seekdb 中）
python scripts/query_seekdb.py
python scripts/query_seekdb.py "SHOW INDEX FROM chunks"
```

期望输出包含 `FULLTEXT` 与 `VECTOR` 两个索引，以及 `documents / chunks / queries` 三张业务表的行数。

---

## 样例 1：混合检索找到「为什么除以 sqrt(d_k)」，并给出块级引用

**目的**：验证向量通道、ngram 全文通道、RRF 融合与块级引用。

**输入**：

- 问题：`注意力机制里为什么要除以 sqrt(d_k)？`
- 集合：全部
- 操作：打开 <http://localhost:8080/#ask>，输入问题，点击「检索并回答」。

**预期结果**：

1. 回答第一句为原文：
   > 除以 sqrt(d_k) 是为了防止点积随维度增大而方差过大，导致 softmax 进入饱和区、梯度变小。 `[2]`
2. 证据卡片 `[2]` 指向《深度学习复习：注意力机制与 Transformer》·「1. 注意力机制在算什么」。
3. 右侧检索轨迹：
   - 向量通道 24 条候选，全文通道 16 条候选，融合 8 条；
   - RRF 列表第 1 名为「2. 自注意力与多头」；
   - `全文模式 = fulltext-ngram`。
4. 点击证据卡片「展开原文」，能看到该段上下文与同文档相邻块。

**指定技术发挥作用的记录**：

```bash
python scripts/query_seekdb.py "SELECT id, heading, LEFT(content, 40) AS head FROM chunks WHERE doc_id IN (SELECT id FROM documents WHERE title LIKE '%注意力%') ORDER BY seq"
```

能看到 `除以 sqrt(d_k)` 所在块真实存在于 `chunks` 表；接口返回的 `chunk_id` 可直接在该表中回查。

**实测**（2026-10-30，Windows 11 / Python 3.13 / 嵌入式 seekdb）：

```text
检索 24 向量 + 16 全文 → 融合 8；检索耗时 31–429 ms（首次冷启动偏高）
端到端 0.5–2.0 s（PowerContext prepare 0.3–1.7 s）；证据 [1][2] 均可在 chunks 表按 id 回查
```

---

## 样例 2：PDF 入库 + 结构化过滤 + 选型结论

**目的**：验证 PDF 解析、集合过滤下推、PDF 页码引用。

**初始数据**：`sample-data/08-向量数据库选型报告.pdf`（2 页，由 `sample-data/_source/08-向量数据库选型报告.html` 打印生成）。

**输入**：

- 问题：`选型结论是什么？`
- 集合：`课程作业`（右上角下拉选择）
- 操作：提问页选择集合后提交。

**预期结果**：

1. 回答：
   > 1. 选择 seekdb 作为主存储。 `[1]`
   > 2. 理由有三：一是同一个引擎覆盖向量、全文与结构化过滤，减少组件数量； `[1]`
2. 证据卡片显示来源类型 `pdf`、标题《课程作业：向量数据库选型对比（PDF）》、小节「第 2 页」。
3. 轨迹里过滤条件为 `集合：课程作业`，向量与全文通道各只有 2 条候选（过滤已下推）。
4. 若把集合切换为「全部」，候选数会明显增加，说明过滤条件确实参与了查询。

**指定技术发挥作用的记录**：

```bash
python scripts/query_seekdb.py "SELECT id, title, source_type, chunk_count FROM documents WHERE collection='课程作业'"
python scripts/query_seekdb.py "SELECT id, seq, heading, LEFT(content, 50) FROM chunks WHERE collection='课程作业' ORDER BY seq"
```

应看到 1 篇 PDF、2 个证据块、`heading` 为「第 1 页 / 第 2 页」。

---

## 样例 3：记忆写入，并在后续提问中复用

**目的**：验证 PowerContext 的真实写入、召回与「跨会话复用」。

**步骤**：

1. 提问页问任意问题后，点击「标记为薄弱点」；或直接调用：

   ```bash
   curl -X POST http://127.0.0.1:8080/api/memories \
     -H "Content-Type: application/json" \
     -d '{"kind":"weakness","text":"薄弱点：RRF 的 k 值怎么影响长尾结果还没吃透，复习时要拿两组排名手算一遍。"}'
   ```

2. 打开「记忆」页，应看到该条记忆，引用形如 `atomic-memory/art_xxx@1`，状态 `active`。
3. **重启应用**（停止 uvicorn 后重新启动），刷新页面：
   - 概览「继续上次」仍显示这条记忆（或其它最近记忆）；
   - 记忆页条数不变；
   - `GET /api/health` 的 `powercontext.scope_id` 不变。
4. 再问：`RRF 的 k 值怎么影响长尾结果？`
   - 回答末尾出现「**记忆提示**：你在 PowerContext 中记录过「薄弱点：RRF 的 k 值……」」；
   - 页面顶部出现绿色「记忆 · ……」标签，标签 `title` 为 artifact 引用。

**预期结果**：记忆在重启后仍存在，且参与了下一次回答；不是内存变量或浏览器 localStorage。

**核对方式**：

```bash
curl http://127.0.0.1:8001/v1/atomic-memory/list \
  -X POST -H "Content-Type: application/json" \
  -d '{"scope_id":"<health 返回的 scope_id>","states":["active"],"limit":50}'
```

或直接看 `curl http://127.0.0.1:8080/api/memories`，`items[].artifact.artifact_id` 与页面一致。

---

## 样例 4：周报生成（seekdb + PowerContext 联合）

**目的**：验证两类数据共同产出一个真实工作流。

**步骤**：

1. 至少完成 1 次提问、写入 1 条薄弱点或待解决记忆。
2. 打开「周报」页，选择「最近 7 天」，点击「生成周报」。
3. 检查 Markdown 中：
   - 「读过的资料」表格来自 seekdb `documents`；
   - 「已解决的问题」来自 `queries`，每条带出处；
   - 「仍待解决」「下周建议」来自 PowerContext 的 weakness / open_question；
   - 顶部概览的「活跃记忆」数量与记忆页一致。
4. 点击「下载 Markdown」，得到 `溯源周报-YYYY-MM-DD.md`。

**实测**（示例数据 + 3 次演示问答 + 7 条记忆）：

```text
新增资料 8 篇；证据块 42；问答 3 次；活跃记忆 7 条（进度 3 / 主题 1 / 偏好 1 / 薄弱点 1 / 待解决 1）
```

---

## 样例 5（可选）：可选模型接入

默认不需要任何 Key。若要验证语义 embedding 或模型改写：

```bash
export EMBEDDING_API_BASE=https://api.example.com/v1
export EMBEDDING_API_KEY=replace-me
export EMBEDDING_MODEL=text-embedding-3-small
# 或
export LLM_API_BASE=https://api.example.com/v1
export LLM_API_KEY=replace-me
export LLM_MODEL=qwen-plus
```

- 配置 embedding 后，点击资料库「重建全部向量与词频」，`/api/health` 的 `embedding.mode` 变为 `semantic-api`。
- 配置 LLM 后，回答方法标记为「模型改写 · 强制引用」；若模型输出没有 `[n]` 引用，会自动回退抽取式。

> 提交材料中不要放真实 Key；`.env.example` 只保留占位值。

---

## 附：一键演示数据

```bash
# 服务已启动的情况下
python scripts/demo.py
```

会写入 4 条主题/偏好/薄弱点/待解决记忆，完成 3 次带引用的问答，并为每次问答保存学习进度记忆；重复执行不会重复写入同一条记忆。

## 附：失败排查

| 现象 | 可能原因 | 处理 |
| --- | --- | --- |
| `/api/health` 中 seekdb false | 数据目录被占用 / 端口冲突 | 停止旧进程；确认只启动一个实例 |
| PowerContext false | 8001 未启动或迁移未完成 | `curl :8001/health/ready`，等待 10s |
| 回答为空 | 资料库为空 | 资料库页「载入 8 篇示例资料」 |
| 证据编号对不上 | 提问后重启过，页面未刷新 | 刷新页面重新提问 |
| PDF 无文字 | 扫描件 | 先 OCR 再上传 |