# 提交清单 · 溯源 SourceTrail

> Qoder × OceanBase 2026 生态赛题 · 分支 `2026-competition-ecosystem` · 资产目录 `qoder/`

## 1. 平台填写信息

| 字段 | 内容 |
| --- | --- |
| 项目名称 | 溯源 SourceTrail |
| 一句话介绍 | 让每个结论都回得到原句的个人学习与科研证据工作台：seekdb 混合检索 + PowerContext 长期记忆 |
| 项目网站 | `https://<your-site>.qoder.site`（发布后替换；可见范围「任何人可访问」） |
| 代码仓库 | `https://github.com/xkr66607/oceanbase-2026-powercontext`（私有，评审可按平台方式申请读取权限） |
| 分支 | `2026-competition-ecosystem` |
| Commit | `31c54099f91edbbd80f673306d5797c52938ac8f`（qoder 资产提交；分支 HEAD 以仓库为准） |
| Qoder 账号 UID | `<填写>` |

> 仓库内项目路径：`qoder/`。运行说明、验证样例、开发记录均在该目录下。
> 提交前请用无痕窗口打开项目网站，确认未登录状态可访问。

## 2. 交付材料

| 材料 | 位置 | 状态 |
| --- | --- | --- |
| 项目源码 | `qoder/app/`、`qoder/scripts/`、`qoder/deploy/` | ✅ |
| 示例数据 | `qoder/sample-data/`（8 篇原创资料，含 1 篇 PDF） | ✅ |
| 运行说明 | [`qoder/docs/runbook.md`](docs/runbook.md) | ✅ |
| 验证样例（4 组） | [`qoder/docs/validation.md`](docs/validation.md) | ✅ |
| 架构与数据模型 | [`qoder/docs/architecture.md`](docs/architecture.md) | ✅ |
| Qoder 开发记录 | [`qoder/docs/qoder-dev-record.md`](docs/qoder-dev-record.md) | ✅（UID/截图待补） |
| Qoder 提示词包 | [`qoder/docs/qoder-prompt-pack.md`](docs/qoder-prompt-pack.md) | ✅ |
| 项目网站 | [`qoder/site/index.html`](site/index.html) | ✅（待发布） |
| 项目网站发布说明 | [`qoder/site/README.md`](site/README.md) | ✅ |
| 运行截图 | `qoder/site/assets/*.png`（6 张，真实运行） | ✅ |
| 使用效果 | 开发者自测指标见 README 第 8 节；真实用户数据待补 | ⚠️ 可选 |
| Qoder 会话截图 / UID | 见开发记录文末清单 | ⚠️ 待账号持有人补充 |

## 3. 运行与验证（评审最短路径）

### Docker

```bash
cd qoder/deploy
docker compose up --build -d
open http://localhost:8080
```

### 本地

```bash
cd qoder
pip install -r requirements.txt
pip install "powercontext[builtin,server,cli]==1.4.1"
cp powercontext.env.example powercontext.env
powercontext server run --env-file powercontext.env --port 8001   # 终端 A
python -m uvicorn app.main:app --port 8080                        # 终端 B
```

### 三个核对点

```bash
curl http://localhost:8080/api/health          # seekdb.ok / powercontext.ok
python scripts/query_seekdb.py                 # documents=8, chunks=42
python scripts/query_seekdb.py "SHOW INDEX FROM chunks"   # FULLTEXT + VECTOR
```

## 4. 指定技术如何生效

| 要求 | 本项目实现 | 可核对位置 |
| --- | --- | --- |
| seekdb 数据存储/查询 | documents/chunks/queries/term_df 四张业务表，MySQL 协议 | `python scripts/query_seekdb.py` |
| seekdb 向量检索 | `VECTOR(1024)` + HNSW，余弦距离，24 候选 | 「检索轨迹」向量通道 / `SHOW INDEX` |
| seekdb 全文检索 | `FULLTEXT ... WITH PARSER ngram`，中文 2-gram | 「检索轨迹」全文通道 |
| seekdb 结构化条件 | collection/tags/doc_id 下推两路 SQL | 提问页集合过滤 |
| PowerContext 记忆写入 | 6 类记忆，`/v1/memory/remember` | 记忆页 artifact 引用 |
| PowerContext 记忆复用 | `/v1/context/prepare` 参与每次提问；重启后仍在 | 「继续上次」/「记忆提示」 |
| PowerContext 记忆检索 | `/v1/atomic-memory/search` | 记忆页搜索框 |

## 5. 截图与录屏建议

1. 项目网站首屏（无痕窗口）；
2. 应用概览页（含「继续上次」与计数）；
3. 一次完整提问：回答 + 证据卡片 + 右侧轨迹；
4. 展开证据原文；
5. 记忆页（artifact 引用）→ 重启 → 仍在；
6. 周报生成与下载；
7. 终端：`query_seekdb.py` 输出的表与索引；
8. Qoder 会话：需求拆解、代码 diff、调试、验证各一段。

## 6. 提交前检查

- [ ] 项目网站在无痕窗口可访问，图片与仓库链接正常
- [ ] 分支与 commit 已推送，平台填写的 SHA 与 `git rev-parse HEAD` 一致
- [ ] 仓库未包含真实 API Key、密码、PAT、Qoder UID 以外的个人信息
- [ ] `qoder/.env.example` 只有占位值；`.env`、`data/` 未被提交
- [ ] Docker 构建与本地两种方式至少一种从零跑通
- [ ] 8 篇示例资料可一键载入；4 组验证样例逐条通过
- [ ] Qoder 账号 UID、会话截图、Sites URL 已补齐
- [ ] 评审结束前不暂停/删除站点

## 7. 已知边界（如实说明）

- 默认向量为本地字符 n-gram TF-IDF，强在术语与字面匹配，弱在同义改写；可配置语义 embedding。
- 抽取式回答只提供证据，不做多篇综述式结论。
- 扫描版 PDF 需先 OCR。
- 当前无公开真实用户数据；站点与 README 只展示可核对的开发者自测指标，不虚构使用人数。