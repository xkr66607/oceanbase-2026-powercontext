# 运行说明（Runbook）

本文从零开始复现「溯源 SourceTrail」。两种方式任选：

- **方式 A：Docker Compose（推荐）** — 2 个容器，不依赖本机 Python。
- **方式 B：本地 Python** — 适合开发与调试，Windows / Linux / macOS 均可。

---

## 0. 端口与组件

| 组件 | 默认端口 | 说明 |
| --- | --- | --- |
| 溯源 Web | `8080` | FastAPI + 静态前端 |
| PowerContext | `8001`（容器内 8000） | 记忆与上下文服务 |
| seekdb | 随机本地端口 | 嵌入式模式由 `pylibseekdb` 启动；server 模式默认 2881 |

浏览器打开 <http://localhost:8080>。

---

## 1. 环境要求

### 方式 A（Docker）

- Docker 24+ / Docker Compose v2
- 4 GB 可用内存、5 GB 磁盘
- 首次构建需要访问 PyPI；运行期不需要外网

### 方式 B（本地）

- Python **3.12**（3.13 也已验证；`pylibseekdb` 提供 cp312-abi3 wheel）
- 可访问 PyPI
- Windows 10/11、Ubuntu 22.04+、macOS 13+

---

## 2. 方式 A：Docker Compose

```bash
cd qoder/deploy
docker compose up --build -d
```

首次构建会：

1. 构建 `suyuan-app`：安装 FastAPI、PyMySQL、pypdf、jieba、`pylibseekdb`；
2. 构建 `suyuan-powercontext`：安装 `powercontext[builtin,server,cli]==1.4.1`；
3. 启动 PowerContext（SQLite 持久化，卷 `powercontext-data`）；
4. 启动应用（嵌入式 seekdb，卷 `app-data`）；
5. 应用首次启动自动建库、建索引、创建 scope，并载入 8 篇示例资料（`AUTO_SEED=true`）。

等待约 30–60 秒（PowerContext 首次迁移较慢），然后：

```bash
docker compose ps
curl http://localhost:8080/api/health
```

期望看到：

- `seekdb.ok = true`，`mode = embedded`，`version` 含 `seekdb-v1.4.0.0`
- `powercontext.ok = true`，`version = 1.4.1`
- `counts.documents = 8`、`counts.chunks = 42`（示例数据载入后）

打开 <http://localhost:8080>，应看到概览页与「继续上次 / 最近问答」。

### 查看日志

```bash
docker compose logs -f app
docker compose logs -f powercontext
```

### 停止 / 清理

```bash
docker compose stop          # 停止，保留数据
docker compose down          # 删除容器，保留卷
docker compose down -v       # 连数据卷一起删除（彻底重置）
```

> 构建时若 PyPI 较慢，可在 `deploy/App.Dockerfile` 与 `deploy/PowerContext.Dockerfile` 里给 pip 加镜像源，例如
> `RUN pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt`。

---

## 3. 方式 B：本地 Python

以下命令在 `qoder/` 目录内执行。Windows 用 PowerShell 的 venv 激活方式。

### 3.1 安装应用依赖

```bash
cd qoder
python -m venv .venv
# Linux / macOS
. .venv/bin/activate
# Windows
# .venv\Scripts\activate

pip install -r requirements.txt
```

`requirements.txt` 中的 `pylibseekdb` 会安装对应平台的 seekdb 运行时（Windows / Linux / macOS）。

### 3.2 启动 PowerContext

```bash
pip install "powercontext[builtin,server,cli]==1.4.1"

# 准备配置文件（把示例复制为实际配置）
cp powercontext.env.example powercontext.env       # Windows: Copy-Item

powercontext server run --env-file powercontext.env --host 127.0.0.1 --port 8001
```

看到 `Uvicorn running on http://127.0.0.1:8001` 即成功；另开终端检查：

```bash
curl http://127.0.0.1:8001/health/ready
```

> 首次启动会执行数据库迁移，约 5–10 秒。配置文件里的 `POWERCONTEXT_HOME` 决定 SQLite 数据位置，默认 `./data/powercontext`。

### 3.3 启动溯源

```bash
# 仍在 qoder/ 目录
python -m uvicorn app.main:app --host 127.0.0.1 --port 8080
```

默认使用**嵌入式 seekdb**：应用进程内启动 seekdb，数据目录 `./data/seekdb`（可用 `SEEKDB_EMBEDDED_PATH` 修改）。首次启动会自动：

- 创建数据库 `suyuan`；
- 创建 `documents` / `chunks` / `queries` / `term_df` / `app_state`；
- 创建 `FULLTEXT ... WITH PARSER ngram` 与 `VECTOR INDEX ... HNSW`；
- 创建 PowerContext scope；
- 若 `AUTO_SEED=true` 且资料库为空，载入 8 篇示例资料。

打开 <http://localhost:8080>。

### 3.4 连接已有 seekdb（可选）

如果评审环境已经提供 seekdb 服务：

```bash
# Linux / macOS
SEEKDB_MODE=server SEEKDB_HOST=127.0.0.1 SEEKDB_PORT=2881 \
SEEKDB_USER=root SEEKDB_PASSWORD= \
POWERCONTEXT_URL=http://127.0.0.1:8001 \
python -m uvicorn app.main:app --host 0.0.0.0 --port 8080
```

或在 `qoder/.env` 中写入：

```ini
SEEKDB_MODE=server
SEEKDB_HOST=127.0.0.1
SEEKDB_PORT=2881
SEEKDB_USER=root
SEEKDB_PASSWORD=
POWERCONTEXT_URL=http://127.0.0.1:8001
```

应用会使用同一套 SQL 在 server 模式建库建表；两种模式的数据模型完全一致。

---

## 4. 配置项

所有配置通过环境变量或 `qoder/.env` 覆盖。完整示例见 `qoder/.env.example`。

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `SEEKDB_MODE` | `embedded` | `embedded` / `server` |
| `SEEKDB_EMBEDDED_PATH` | `./data/seekdb` | 嵌入式数据目录 |
| `SEEKDB_DATABASE` | `suyuan` | 业务库名 |
| `SEEKDB_HOST` / `SEEKDB_PORT` | `127.0.0.1` / `2881` | server 模式连接 |
| `SEEKDB_USER` / `SEEKDB_PASSWORD` | `root` / 空 | server 模式凭据 |
| `POWERCONTEXT_URL` | `http://127.0.0.1:8001` | PowerContext 地址 |
| `POWERCONTEXT_SCOPE_TITLE` | `溯源 · 个人学习空间` | 首次创建的 scope 标题 |
| `APP_PORT` | `8080` | 仅本地脚本使用；uvicorn 命令行优先 |
| `AUTO_SEED` | `true` | 空库时自动载入示例资料 |
| `EMBEDDING_DIM` | `1024` | 向量维度，建表后不要改 |
| `EMBEDDING_API_BASE` / `_KEY` / `_MODEL` | 空 | 可选语义 embedding（OpenAI 兼容） |
| `LLM_API_BASE` / `_KEY` / `_MODEL` | 空 | 可选回答改写（OpenAI 兼容） |

> `EMBEDDING_*` 与 `LLM_*` 都是可选项。默认完全离线，评审不需要任何 Key。
> 注意：Windows 下 `.env` 中的反斜杠会被 dotenv 解析为转义，路径请使用 `/`。

---

## 5. 数据位置与重置

| 模式 | 数据位置 |
| --- | --- |
| 本地嵌入式 | `qoder/data/seekdb` |
| 本地 PowerContext | `qoder/data/powercontext` |
| Docker | 卷 `app-data`、`powercontext-data` |

重置业务库（保留 PowerContext 记忆）：

```bash
cd qoder
python -m app.cli reset --yes
```

重置全部（含记忆）：

```bash
# 本地
rm -rf data/seekdb data/powercontext
# Docker
cd deploy && docker compose down -v
```

`python -m app.cli reset --yes` 需要应用已停止（嵌入式 seekdb 同一数据目录只允许一个进程）。

---

## 6. 启动后自检清单

- [ ] `GET /api/health`：`seekdb.ok`、`powercontext.ok` 都为 true
- [ ] `GET /api/docs`：`documents = 8`、`chunks = 42`
- [ ] 提问「注意力机制里为什么要除以 sqrt(d_k)？」→ 首条证据是原文解释，带 `[2]`
- [ ] 右侧轨迹：向量 24 条、全文 16 条、RRF 融合 8 条
- [ ] 点击「记住这次学习」→ 记忆页出现 `atomic-memory/...@1`
- [ ] 重启应用 → 概览「继续上次」仍能读到记忆
- [ ] 「周报」→ 生成 Markdown，含资料表、问答与待办

逐条样例见 **[validation.md](validation.md)**。

---

## 7. 常见问题

**Q1：8080 / 8001 被占用。**
换端口：`python -m uvicorn app.main:app --port 8090`；同时把 `POWERCONTEXT_URL` 指向实际端口。Docker 方式改 `deploy/docker-compose.yml` 的 `ports`。

**Q2：`pylibseekdb` 安装失败或导入失败。**
确认 Python 3.12+ 且平台有 wheel（Windows amd64 / Linux x86_64 / macOS 13+）。若公司网络限制大包，可先用 `SEEKDB_MODE=server` 连接已有 seekdb。

**Q3：健康检查里 PowerContext 是 false。**
先看 `curl http://127.0.0.1:8001/health/ready`；若是 503，等迁移完成；若是连接拒绝，检查端口与 `POWERCONTEXT_URL`。应用会降级运行（仍可检索与回答，只是没有记忆）。

**Q4：首次提问 3–4 秒，后面 0.5–2 秒。**
首次调用 PowerContext 需要加载 FTS/上下文组件；之后 prepare 仍有 0.3–1.7 秒波动，属基础记忆模式的正常范围。检索本身 10–110 ms，可从轨迹面板分开核对「检索耗时」与「记忆准备」。

**Q5：中文全文检索没有命中。**
seekdb 的 ngram 索引对 1 个汉字的查询不友好；换成 2 字以上的关键词。若全文通道返回 0，代码会自动降级为 `LIKE` 关键词兜底，并在轨迹里标记 `keyword-fallback`。

**Q6：上传扫描版 PDF 报「没有可提取的文字」。**
需要先 OCR（例如 `ocrmypdf`），再上传。PDF 解析使用 `pypdf`，只读取文本层。

**Q7：Docker 构建慢。**
PowerContext 依赖较多，首次构建 5–10 分钟正常；后续有层缓存。国内网络可为 pip 配置镜像源。

**Q8：应用启动报 `PermissionError` 或数据库被占用。**
同一 `data/seekdb` 目录只能有一个进程；先停止旧应用。Windows 下不要用两个终端同时启动。

**Q9：向量维度想改。**
`EMBEDDING_DIM` 只影响新建表；已有库需要重置（见第 5 节）后重新入库。

---

## 8. 版本

| 组件 | 版本 |
| --- | --- |
| 溯源 | 1.0.0 |
| seekdb | 1.4.0.0（`pylibseekdb` 1.4.0.post2） |
| PowerContext | 1.4.1 |
| Python | 3.12（3.13 验证通过） |

运行环境与实测记录见 `docs/validation.md` 与 `docs/qoder-dev-record.md`。