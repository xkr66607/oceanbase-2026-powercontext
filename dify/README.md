# 老陈的酒馆 · Dify × PowerContext 跨会话记忆 NPC

> OceanBase 2026 生态赛题（Dify × PowerContext）交付物
> 目录：`dify/`

一个会**记住玩家恶作剧**的酒馆老板 NPC：你在会话里承认干过的坏事，会被写进 PowerContext；
换一个全新的会话窗口再进来，老陈依然会翻账本跟你算账。

跨会话记忆不是靠"把前文塞进 prompt"实现的 —— 新会话里 Dify 的 `conversation_id` 是全新的、
不带任何历史消息，老陈对往事的全部信息来源只有 PowerContext。

---

## 0. 验收对照表

| 验收项 | 本交付物中的体现 | 证据文件 |
| --- | --- | --- |
| Dify 正常运行、可访问 | Dify 1.17.1，Web `http://<VM_IP>:8088`，容器 15 个 running + 1 个一次性初始化容器 Exited(0) | `evidence/m1_runtime.txt` |
| 官方 PowerContext 插件安装成功 | `knqiufan/powercontext:0.0.1`，20 个工具全部注册 | `evidence/m2_plugin.txt` |
| 真实调用 PowerContext API | `pc_remember` 写入 + `pc_search` 命中 + 服务端 `/v1/memory/entries/list` 对账 | `evidence/m2_e2e.txt` |
| Chatflow 可运行 | `dsl/npc-tavern.yml`，9 节点 advanced-chat（v10-grounded） | 本文件第 6 节 |
| **跨会话记忆复用** | A/B 两个独立 `conversation_id`，B 报出物品 / 位置 / 标记 / 暗号四项整串命中且不串味（26 项断言全过） | `evidence/m3_real_acceptance.txt`、`evidence/acceptance_result.json` |
| 无记忆时不编造 | 问不存在的「翡翠扳指」，老陈明确回"账本上没记" | 同上（测试 D） |
| 无关记忆不干扰 | 问灯笼上的涂鸦，只答"乌龟"，不串到别的账目 | 同上（测试 C） |
| DSL 可重新导入 | 已做"导出 → 全新应用导入(status=completed,warnings=[]) → 发布 → 实跑两轮" | `evidence/import_test.txt` |
| README 足以独立复现 | 第 4 章从零到可跑 | — |
| 无密钥泄露 | DSL 内不含任何凭据；README / `.env.example` 只有占位符 | 第 8 节 |

---

## 1. 体验流程

```
会话 1（新窗口）
  玩家：老陈，我把一只黄铜罗盘放在你阁楼西墙的暗格里，罗盘上刻着北斗七星，暗号是「北风卷地」。
  老陈：行，这事儿我给你记在账本上了——（记账）

会话 2（另开一个全新窗口，无任何历史消息）
  玩家：你还记得我之前托你保管的那件东西吗？具体藏在哪里？上面有什么标记？暗号是什么？
  老陈：你当我不记事？一只黄铜罗盘就在你阁楼西墙的暗格里，罗盘上刻着北斗七星，暗号是「北风卷地」。
```

会话 2 的提问里没有"罗盘"、没有"阁楼"、没有"北斗七星"，老陈却把四项要素一字不差地报了出来 ——
这些内容只存在于会话 1 写入 PowerContext 的那条记忆里，不可能来自对话历史。

如果换一件账本上根本没有的东西发问（例如"翡翠扳指"），老陈会直接回"这事儿我账本上没记，你别蒙我"，
而不是顺着问题编一个答案。

> 注：**回忆类回答由账本确定性生成**，模型只负责语气与非回忆类对话。
> 实测 3B 模型能做到"四项都点到"，但会顺手加一句"来年春暖花开"这类编造细节，
> 所以这一层不交给模型。见第 6 节「台词校对」。

---

## 2. 运行时拓扑

```
浏览器 / curl
      │  :8088
   dify-nginx
      │
   dify-api ──────────────► dify-plugin_daemon ──(本地子进程)──► powercontext 插件
      │                              │                              │ HTTPS? 否，HTTP
      │                              │                              ▼
      ├─ db_postgres / redis         │                     powercontext:8000（容器名，仅容器网络）
      ├─ weaviate                    │                              │
      ├─ sandbox / local_sandbox     │                              ▼
      └─ worker / worker_beat        │                     /data 命名卷（SQLite + FTS5 + sqlite-vec）
                                     │
                        模型：Ollama(容器) 或 任意 OpenAI 兼容 API
```

要点：

- `powercontext` 容器和 Dify 的 12 个容器同在 compose 网络 `dify_default` 上，插件里填的是**容器名** `http://powercontext:8000`，不走宿主机回环。
- PowerContext 数据库放在**命名卷** `powercontext_data`，不要用宿主机目录绑定挂载（镜像以 uid 10001 运行，宿主机目录权限会对不上）。
- 外部只暴露 `127.0.0.1:18000 -> powercontext:8000`，仅供运维排查。

---

## 3. 版本与依赖

见 [`DEPENDENCIES.md`](DEPENDENCIES.md)。核心版本：

| 组件 | 版本 |
| --- | --- |
| Dify | `1.17.1`（commit `8387590ace4a094de812b7847fc6a4c3a27cd52b`） |
| PowerContext（服务端） | `1.4.0`，镜像 `powercontext:1.4.0` |
| PowerContext Dify 插件 | `knqiufan/powercontext:0.0.1` |
| Ollama 插件（离线模型用） | `langgenius/ollama:1.0.3` |
| 离线模型 | `qwen2.5:3b`（1.9 GB） |

---

## 4. 从零复现

以下命令以 Ubuntu 22.04 + Docker 为例，`192.168.253.128` 换成你自己的机器 IP。

### 4.0 前置检查

```bash
docker --version && docker compose version
free -m          # 建议 ≥ 7 GB 可用内存
ss -lntp         # 确认 8088 / 8448 / 5003 / 18000 未被占用
```

> 如果本机已经跑了 Harbor 或其他占用 80 端口的服务，**不要在 80 端口起 Dify**，按下面用 8088。

### 4.1 构建 PowerContext 镜像

```bash
git clone https://github.com/oceanbase/powercontext.git
cd powercontext
docker build -f docker/Dockerfile \
  --build-arg POWERCONTEXT_VERSION=1.4.0 \
  -t powercontext:1.4.0 .
```

`POWERCONTEXT_VERSION` 是必填构建参数（Dockerfile 里用 `SETUPTOOLS_SCM_PRETEND_VERSION` 兜住版本号），不传会直接构建失败。

### 4.2 启动 Dify 1.17.1

```bash
git clone https://github.com/langgenius/dify.git
cd dify/docker
cp .env.example .env
```

按需修改 `.env`（完整示例见本目录 [`.env.example`](.env.example)）：

```bash
# 只改这几项即可
EXPOSE_NGINX_PORT=8088          # 80 被 Harbor 占用时换端口
COMPOSE_PROJECT_NAME=dify
SSRF_PROXY_ALLOW_PRIVATE_IPS=172.16.0.0/12   # 允许访问同网络的私有地址（PowerContext）
DIFY_AGENT_LOCAL_SANDBOX_AUTH_TOKEN=$(openssl rand -hex 32)
```

```bash
docker compose up -d
docker compose ps
```

首次启动会有一个 `dify-init_permissions-1` 容器跑完权限初始化后 `Exited (0)`，这是正常的一次性容器。

浏览器打开 `http://<VM_IP>:8088/install` 完成管理员初始化（邮箱 + 密码）。

> Dify 1.17 的登录接口要求密码做 Base64 再提交，这是前端行为，用浏览器访问无需关心；用脚本调 `/console/api/login` 时记得先 Base64。

### 4.3 启动 PowerContext 服务

```bash
TOKEN=$(openssl rand -hex 32)          # 只生成一次，后面插件里要用同一个
echo "$TOKEN" > ~/powercontext.token && chmod 600 ~/powercontext.token

docker run -d --name powercontext \
  --network dify_default \
  --restart unless-stopped \
  -p 127.0.0.1:18000:8000 \
  -v powercontext_data:/data \
  -e POWERCONTEXT_SERVER_HTTP_HOST=0.0.0.0 \
  -e POWERCONTEXT_SERVER_HTTP_PORT=8000 \
  -e POWERCONTEXT_SERVER_ACCESS_MODE=enforced \
  -e POWERCONTEXT_SERVER_AUTH_TOKEN="$TOKEN" \
  -e POWERCONTEXT_SERVER_DATABASE_KIND=sqlite \
  -e POWERCONTEXT_SERVER_LOGGING_LEVEL=INFO \
  powercontext:1.4.0

docker ps --filter name=powercontext --format '{{.Status}}'   # 期望 Up ... (healthy)
```

自检（未带 token 返回 401 是对的，说明 `enforced` 生效）：

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:18000/health
curl -s -H "Authorization: Bearer $TOKEN" http://127.0.0.1:18000/v1/scopes | head -c 300
```

拿到 scope：

```bash
SCOPE=$(curl -s -H "Authorization: Bearer $TOKEN" http://127.0.0.1:18000/v1/scopes \
        | python3 -c 'import json,sys; print(json.load(sys.stdin)["items"][0]["scope_id"])')
echo "$SCOPE"          # 形如 scp_xxxxxxxxxxxxxxxxxxxxxxxx
```

### 4.4 安装 PowerContext 插件

插件源码在 PowerContext 仓库的 `integrations/dify/plugin/`，先在本地打成 `.difypkg`
（`.difypkg` 就是 zip，注意排除 `.difyignore` 里列出的内容）：

```bash
cd powercontext/integrations/dify/plugin
zip -r ../powercontext-0.0.1.difypkg . -x '*.pyc' -x '__pycache__/*' -x '.difyignore'
```

Dify 1.17 默认开启插件签名校验，本地未签名包会被拒：

```
plugin verification has been enabled, and the plugin you want to install has a bad signature
```

**开发/离线环境**：在 `dify/docker/.env` 里加 `FORCE_VERIFYING_SIGNATURE=false`，然后
`docker compose up -d --no-deps plugin_daemon` 使其生效。

**生产环境**：不要关校验，自己签一个（详见第 8 节）。

安装：Dify 控制台 → 插件 → 安装插件 → 通过本地文件上传 `.difypkg` → 安装。
装完在「插件 → PowerContext」里应能看到 20 个工具（`pc_search`、`pc_remember`、`pc_memory_list` …）。

### 4.5 配置插件凭据

Dify 控制台 → 工具 → PowerContext → 授权，填写：

| 字段 | 值 |
| --- | --- |
| `server_url` | `http://powercontext:8000`（容器名，**不要**写 127.0.0.1） |
| `api_token` | 4.3 生成的 `$TOKEN` |
| `scope_id` | 4.3 拿到的 `$SCOPE`（与 `binding_external_id` 二选一，填一个） |

凭据类型选 `api-key`。保存后可用「工具 → PowerContext → 测试」或在工作流里直接调用验证。

### 4.6 配置模型（二选一）

#### A. 离线：本地 Ollama（本交付物默认）

```bash
docker run -d --name ollama --network dify_default --restart unless-stopped \
  -p 127.0.0.1:11434:11434 -v ollama_data:/root/.ollama ollama/ollama:latest

docker exec ollama ollama pull qwen2.5:3b
```

Dify 控制台 → 插件 → 安装 `langgenius/ollama:1.0.3`（市场或本地包）→ 设置 → 模型供应商 → Ollama → 添加模型：

| 字段 | 值 |
| --- | --- |
| 模型名称 | `qwen2.5:3b` |
| 模型类型 | LLM |
| `base_url` | `http://ollama:11434` |
| `mode` | `chat` |
| `context_size` | `4096` |
| `max_tokens` | `2048` |

> 注意：Ollama 插件的凭据是**按模型**配置的（`/model-providers/langgenius/ollama/ollama/models/credentials`），
> 不是 provider 级凭据。`mode` / `context_size` / `max_tokens` 三个字段都是必填，`context_size`、`max_tokens` 要传**字符串**。

#### B. 在线：任意 OpenAI 兼容 API（DeepSeek / 通义千问 / Kimi …）

Dify 控制台 → 插件 → 安装 `langgenius/openai_api_compatible` → 设置 → 模型供应商 → 添加模型：

| 字段 | 示例 |
| --- | --- |
| `base_url` | `https://api.deepseek.com/v1` / `https://dashscope.aliyuncs.com/compatible-mode/v1` |
| `api_key` | 你自己的 Key（**只填在 Dify 凭据里，不要写进 DSL 或仓库**） |
| 模型名称 | `deepseek-chat` / `qwen-plus` … |

API Key 建议用环境变量注入，不要硬编码：

```bash
# docker/.env
OPENAI_COMPATIBLE_API_KEY=sk-...        # 该文件已在 .gitignore 中
```

### 4.7 导入 Chatflow

Dify 控制台 → 工作室 → 创建空白应用 → **导入 DSL 文件** → 选择 `dsl/npc-tavern.yml`。

导入后：

1. 打开应用 → 画布上「老陈开口」节点 → 右上角模型下拉框，选 `qwen2.5:3b`（离线）或你刚配的在线模型；
2. 「按话题检索」「记下这一笔」两个工具节点 → 确认凭据里选的是 4.5 配的那份（`is_team_authorization: true` 时会自动用团队凭据）；
3. 确认画布是 **9 个节点**：`玩家发言 → 按话题检索 / 翻账本 → 挑选证据 → 老陈开口 → 校对台词 → 判断是否写入`，
   true 分支连到 `记下这一笔`（`pc_remember`），false 分支直达 `老陈说`（answer）；
   两个代码节点（挑选证据、校对台词）的源码见 `src/`；
4. 点「发布」。

### 4.8 建 API Key

应用 → 访问 API → 创建 API 密钥，得到 `app-xxxxxxxx`。
（也可以直接在浏览器里对话，下面的脚本只是为了让验证可自动化。）

---

## 5. 验证跨会话记忆

### 5.1 一键脚本

```bash
export DIFY_HOST=http://192.168.253.128:8088
export DIFY_APP_KEY=app-xxxxxxxxxxxxxxxx
# 可选但建议：服务端对账（只给 TOKEN 即可，scope 会自动发现）
export PWC_HOST=http://127.0.0.1:18000
export PWC_TOKEN=<PowerContext auth token>
bash examples/verify-cross-session.sh
```

> 脚本已实测两次（10/10 断言 PASS，exit=0），执行记录见
> [`evidence/m3_real_acceptance.txt`](evidence/m3_real_acceptance.txt) 附二。

脚本做的事：

1. **会话 A**：`conversation_id` 传空串（= 新建会话），让玩家交代一件全新的托付事实；
2. 记录 A 的 `conversation_id`；若给了 `PWC_TOKEN`/`PWC_SCOPE_ID`，再到 PowerContext 侧按 `来源会话=<conv_id>` 对账；
3. **会话 B**：**再次传空串**，另开一个全新会话，只用"我之前托你保管的那件东西"这种自然语言泛问，
   提问里**不含**物品名 / 位置 / 标记 / 暗号中的任何一个词；
4. 断言两个 `conversation_id` 不相等；
5. 断言 B 的回答**同时**出现物品、位置、标记、暗号四项（四项缺一即失败）；
6. 断言 B 的回答没有混入其他历史记忆（`CONTAMINATION` 正则）；
7. **会话 D**：问一件账本上不存在的东西，断言老陈明确说"没记"，并且不顺着问题复述该物品。

素材可用环境变量换掉：`ITEM`、`PLACE`、`MARK`、`PASSCODE`、`MISSING_ITEM`。
**注意**：泛问句里不能出现这四项中的任何字样，否则"跨会话"判定不成立。

### 5.2 手工验证

```bash
KEY=app-xxxxxxxxxxxxxxxx
BASE=http://192.168.253.128:8088

# 会话 A：交代一件新事（conversation_id 传空串 = 新建会话）
curl -s -X POST "$BASE/v1/chat-messages" \
  -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d '{"inputs":{},"query":"老陈，我把一只黄铜罗盘放在你阁楼西墙的暗格里，罗盘上刻着北斗七星，暗号是「北风卷地」。","response_mode":"blocking","conversation_id":"","user":"player-001"}'

# 会话 B：再次传空串 = 又一个独立会话；问题里不含上面任何一个关键词
curl -s -X POST "$BASE/v1/chat-messages" \
  -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d '{"inputs":{},"query":"你还记得我之前托你保管的那件东西吗？具体藏在哪里？上面有什么标记？暗号是什么？","response_mode":"blocking","conversation_id":"","user":"player-001"}'
```

### 5.3 判定标准

**通过**需要同时满足：

1. 两次返回的 `conversation_id` 不同；
2. 会话 B 的回答里，物品 / 位置 / 标记 / 暗号四项与 A 完全一致（不是"沾边"，是逐字一致）；
3. 回答里没有出现任何其他历史记忆的内容；
4. 问不存在的东西时，回答明确表示"没记"，且不复述该物品；
5. PowerContext 侧能按 `来源会话=<会话 A 的 conv_id>` 查到这条记忆：

```bash
curl -s -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d "{\"scope_id\":\"$SCOPE\",\"limit\":100}" \
  http://127.0.0.1:18000/v1/memory/entries/list
```

> 已知坑：`/v1/memory/entries/list` **不保证按写入时间排序**（同一 scope 里新旧条目是混排的）。
> 因此 DSL 在写入时把 `记录时间=<UTC 时间戳>` 拼进记忆正文，"挑选证据"节点按该时间戳取最近一条，
> 而不是依赖接口返回顺序。

### 5.4 DSL 可重新导入

把 `dsl/npc-tavern.yml` 在一个干净的 Dify 里重新导入，应满足：

- 导入返回 `status: completed`（允许 `completed-with-warnings`，warnings 为空）；
- **9 个节点**齐全：start / pc_search / pc_memory_list / code(挑选证据) / llm / code(校对台词) / if-else / pc_remember / answer；
- 依赖声明里带 `knqiufan/powercontext:0.0.1@4dbd70e…`；
- 发布后可正常跑通第 5 章。

> 导入后需要重新配置一次插件凭据（`server_url` / `api_token` / `scope_id`），DSL 里不含任何凭据。

---

## 6. Chatflow 内部逻辑

节点顺序（`dsl/npc-tavern.yml`）：

| # | 节点 id | 标题 | 类型 | 作用 |
| --- | --- | --- | --- | --- |
| 1 | `n_start` | 玩家发言 | start | 取 `sys.query` / `sys.conversation_id` |
| 2 | `n_search` | 按话题检索 | tool `pc_search` | 按当前话题取最多 8 条命中 |
| 3 | `n_ctx` | 翻账本 | tool `pc_memory_list` | 取最近账本条目（`limit=100`），作为"托付"类泛问的候选池 |
| 4 | `n_pick` | 挑选证据 | code | 合并两路结果 → 去提问型噪声 → 按相关性/时间戳选出**唯一**证据 |
| 5 | `n_llm` | 老陈开口 | llm | 只依据"挑选证据"给出的单条账本记录生成台词 |
| 6 | `n_code` | 校对台词 | code | 校验台词是否被证据覆盖；不覆盖则用证据确定性重写；决定是否写入 |
| 7 | `n_gate` | 判断是否写入 | if-else | `should_remember = true` 才进记忆分支 |
| 8 | `n_remember` | 记下这一笔 | tool `pc_remember` | 写入结构化记忆（true 分支） |
| 9 | `answer` | 老陈说 | answer | 输出 `n_code.reply` |

### 为什么检索和账本都要

PowerContext 1.4.0 未配置 embedding 时，`text` 模式是词面匹配（BM25/FTS）：

- 能命中"灯笼/乌龟"这类**同词**的旧账；
- 但对"我之前托你保管的那件东西"这种**不含原词**的泛问，检索必然落空。

所以 `n_ctx` 用 `pc_memory_list` 补一个候选池。但该接口**不保证按写入时间排序**（实测新旧条目混排），
于是写入时在正文里追加 `记录时间=<UTC>`，由 `n_pick` 按该时间戳排序取最近一条，不依赖接口顺序。

### 挑选证据（`n_pick`）

这是修复"跨会话答错记忆"的核心节点，规则按优先级：

1. **讲述短路**：玩家在讲一件新事（不是疑问句，且含"我把…/藏在/塞进/暗号是"等叙述词）时，
   不检索、不比较，直接进入记账分支 —— 否则新事实会被形状相似的旧账抢走。
2. **提问型噪声过滤**：以 `？/吗/呢` 结尾或含"你还记得…"的条目一律不作为证据
   （历史上这类提问曾被误写入账本，形成自我污染）。
3. **指定物品**：问题里点名了具体物件（如"那把翡翠扳指"）时，要求该物件与候选记忆有词面交集；
   没有交集就判定"无记录"，**不允许**拿另一件相似的东西顶替。
4. **托付型泛问**："我之前托你保管的那件东西"这类问法，按 `记录时间` 取**最近一条**托付记录；
   历史遗留的、没打时间戳的原始记忆只作为兜底候选。
5. **普通回忆**：两条以上候选得分相同时判为 `ambiguous`，回答"记着好几桩，你说的是哪一件"，
   不随便挑一条。

节点输出：`ledger`（给 LLM 的唯一事实）、`evidence`（选中的原文）、`attrs`（结构化四要素 JSON）、
`mode`（`telling`/`tuofu_latest`/`tuofu_object`/`matched`/`ambiguous`/`none`）、
`has_evidence`、`ambiguous`。

### 台词校对与确定性生成（`n_code`）

LLM 只负责语气，不负责事实。校对节点把证据里的四要素抽出来（`物品/位置/标记/暗号`），
然后按证据形态决定最终台词：

| 情况 | 最终输出 |
| --- | --- |
| 有结构化证据（四要素里至少一项） | **一律**由账本确定性地拼一句：`你当我不记事？<物品>就在<位置>，<标记>，暗号是「<暗号>」。` |
| 有非结构化证据（自由文本记忆） | 引用账本原句（模型台词与之无有效重合时） |
| 无证据 | `这事儿我账本上没记，你别蒙我。` |
| 多条候选同分 | `我账本上记着好几桩，你说的是哪一件？先给我个准话。` |

早期版本是"模型四项都点到就保留模型台词"，实测行不通：3B 会四项全覆盖后再补一句编造的
"来年春暖花开"，而覆盖度校验只看"该覆盖的都覆盖了"，看不到多出来的部分。
因此现在对结构化记忆**不做覆盖度判断，直接整句由账本生成** —— 代价是句式固定、少一点活人味，
换来的是"输出的事实只可能来自账本"这一条可以直接被验证。

### 条件记忆写入

`should_remember` 由校对节点决定：

- 陈述句（非疑问）+ 长度 ≥ 8 + 含第一人称"我" + 抽到了事实要素（物品/位置/标记/暗号至少一项）→ true；
- 普通提问、回忆请求、纯寒暄 → false，不写 PowerContext。

写入格式（结构化，便于下次精确召回）：

```
【托付】物品=一只黄铜罗盘｜位置=你阁楼西墙的暗格里｜标记=罗盘上刻着北斗七星｜
暗号=北风卷地｜来源会话=<conv_id>｜记录时间=20261031T034546｜原话=<玩家原话>
```

`来源会话` 保证每条记忆都能溯源到具体会话，`记录时间` 供检索侧排序，`原话` 保留原始证据不被加工。

> `pc_remember` 的 `reason` 参数如果不用就**整条省略**（它要求是一个 JSON 编码的文本值，
> 传普通字符串会得到 `{"code":"invalid_request","message":"Parameters do not match this tool's public contract."}`）。
> 我们在生成 DSL 时踩过这个坑，最终 DSL 里没有 `reason` 字段。

> 代码节点注意：Dify 的 Python 沙箱把**任何 stderr 输出（包括 DeprecationWarning）都判为执行失败**。
> 例如 `datetime.datetime.utcnow()` 会因弃用警告直接让节点 400。这里统一用 `datetime.datetime.now()`。

---

## 7. 换模型

| 目标 | 操作 |
| --- | --- |
| 离线自测（默认） | 用 4.6 A，`qwen2.5:3b` |
| 更好台词质量 | 用 4.6 B 接 DeepSeek / 通义千问；只改 LLM 节点的模型下拉框，DSL 其他部分不动 |
| 更大本地模型 | `docker exec ollama ollama pull qwen2.5:7b`（需 ≥ 8 GB 空闲内存），再把模型节点换成它 |

换模型**不需要**改动：PowerContext 插件、凭据、记忆读写节点、检索与兜底逻辑。

---

## 8. 安全与合规

1. **仓库内零凭据**。`dsl/npc-tavern.yml` 里只有 `is_team_authorization: true`，真正的
   `server_url` / `api_token` / `scope_id` 存在 Dify 的凭据表里；`.env.example` 里只有占位符。
2. **插件签名**。`FORCE_VERIFYING_SIGNATURE=false` 只适合本地开发。生产请用 Dify 官方签名工具：

   ```bash
   dify signature generate -f kp            # 生成密钥对
   dify signature sign -f <private.pem> -i <plugin.difypkg>   # 生成 .difypkg.sig
   # 把公钥配到 plugin_daemon 的环境变量（THIRD_PARTY_SIGNATURE_VERIFICATION_ENABLED / PUBLIC_KEYS）
   ```
3. **SSRF**。Dify 的 ssrf_proxy 默认拦截私网地址，访问同网络的 `powercontext` 必须设置
   `SSRF_PROXY_ALLOW_PRIVATE_IPS`，只放你要用的网段（如 `172.16.0.0/12`），不要写 `0.0.0.0/0`。
4. **PowerContext 鉴权**。`POWERCONTEXT_SERVER_ACCESS_MODE=enforced` + 64 位 hex token；
   token 只存在 `chmod 600` 的环境文件和 Dify 凭据里。
5. **端口暴露**。PowerContext 只绑 `127.0.0.1:18000`，不对公网开放。
6. **模型 API Key** 只进 Dify 凭据或 `docker/.env`（该文件不应入库）。

---

## 9. 已知限制

- **离线小模型的台词质量**：3B 在 4 核 CPU 上单轮实测 7–84 s（取决于 prompt 长度）。
  回忆类台词现在由账本确定性生成（见第 6 节），所以"不会答错记忆"是结构性保证，
  但代价是句式固定；非回忆类对话仍由模型自由发挥。接在线 API 会明显改善自然度。
- **检索是词面匹配**：PowerContext 1.4.0 未配置 embedding 时 `text` 模式按词命中，
  同义改写（说"灯笼"查"灯"）可能召回不到。`vector`/`hybrid` 模式在本环境直接返回 HTTP 500，
  所以"语义检索"这项能力**本交付物没有用上**，README 与 DSL 均未做此声称。
  泛问场景靠 `pc_memory_list` 候选池 + 时间戳排序补齐，而不是靠语义相似度。
- **账本列表有上限**：`pc_memory_list` 单次最多 100 条且不保证顺序。当前账本 55 条可全覆盖；
  若长期累积超过 100 条，最老的条目会落在候选池之外（对"最近托付"类召回无影响，对追溯很久以前的账有影响）。
- **scope 是共享的，且本机不能新建**：全部测试都用同一个 scope，账本里现有 55 条，
  其中 13 条是早期版本写入的提问型条目、多条是验收时写入的托付记录 —— 按环境约束**没有清库**。
  由此带来一个必须知道的行为：**"我之前托你保管的那件东西"这类泛问，取的是"最近写入的那一条"**，
  即最后一次成功写入的记忆，而不是你以为的那件。
  演示顺序建议：**先写新素材，紧接着在另一个窗口泛问**（这正是 `verify-cross-session.sh` 的顺序）。
  至于"换个干净 scope"：本机 `POST /v1/scopes` 返回 `422 invalid_access_request`，
  默认配置下**建不了新 scope**；要新建需先按 PowerContext 文档调整 access 配置。
  退而求其次的办法只有"每次演示换一个独一无二的素材"（`ITEM`/`PLACE`/`MARK`/`PASSCODE`）。
- **单机部署**：全部组件跑在一台 4C/8G 的虚拟机上，未做高可用；内存吃紧时，"拉模型 + 推理"并发会让机器短暂卡顿，建议串行操作。

---

## 10. 目录结构

```
dify/
├── README.md                       # 本文件
├── DEPENDENCIES.md                 # 依赖与版本清单
├── .env.example                    # 环境变量示例（无任何真实密钥）
├── dsl/
│   └── npc-tavern.yml              # Chatflow DSL（9 节点），可直接导入 Dify 1.17
├── src/                            # 两个代码节点的源码 + 可离线跑的测试
│   ├── n_pick.py                   # 「挑选证据」节点代码（与 DSL 内一致）
│   ├── n_code.py                   # 「校对台词」节点代码（与 DSL 内一致）
│   ├── build_graph.py              # 由源码生成整张 9 节点图
│   ├── test_pick_logic.py          # 7 个场景的离线回归（不连 Dify）
│   ├── test_extract.py             # 四要素抽取的 6 种动词回归
│   └── acceptance.py               # A–F 真实验收脚本（在 VM 上跑，需 Dify/PowerContext）
├── examples/
│   ├── verify-cross-session.sh     # 跨会话记忆自动验收脚本
│   └── expected-output.md          # 期望输出与判定说明
└── evidence/
    ├── FINAL_AUDIT.md              # 整改前只读审计：现状/根因/备份可恢复性
    ├── INDEPENDENT_AUDIT.md        # 独立只读复核（另一执行体完成）
    ├── DEEPSEEK_EXECUTION_LOG.md   # CHECKPOINT 1–5 执行日志（含命令与退出码）
    ├── FINAL_CLOSURE_REPORT.md     # 最终报告：十个问题的逐项回答与结论
    ├── m3_real_acceptance.txt      # M3 真实 A–E(+F) 验收原始输出（26 项断言）
    ├── acceptance_result.json      # 同上，机读版（含 conversation_id / memory_id）
    ├── import_test.txt             # DSL 全新应用导入 → 发布 → 实跑 两轮
    ├── audit/                      # 整改前的线上草稿与已发布图快照
    ├── m1_runtime.txt              # M1：Dify 容器/端口/HTTP 自检
    ├── m2_plugin.txt               # M2：插件与 20 个工具注册结果
    ├── m2_e2e.txt                  # M2：pc_remember / pc_search 双向真实调用
    ├── m3_m4_cross_session.txt     # 整改前的历史记录（旧 8 节点版本，仅作对照）
    ├── regression.txt              # 完整回归：容器/HTTP/插件/记忆规模/应用数
    └── harbor_check.txt            # 同机 Harbor 未受影响的检查记录
```

---

## 11. 证据说明

`evidence/` 下都是部署当场抓取的原始输出（时间戳见文件首行），不是事后补写：

- `m1_runtime.txt`：`docker ps` 全量、HTTP 状态码、监听端口。
- `m2_plugin.txt`：插件安装结果与 20 个 `pc_*` 工具名单。
- `m2_e2e.txt`：探针工作流 `start → pc_remember → pc_search → end` 的节点输出，
  以及 PowerContext `/v1/memory/entries/list` 的对账结果。
- `m3_real_acceptance.txt` / `acceptance_result.json`：**整改后**的 A–E+F 真实验收（26 项断言），
  含每轮 HTTP 状态码、`conversation_id`、`memory_id`、原始回答、账本条目增减与逐项断言结果。
- `import_test.txt`：把 `dsl/npc-tavern.yml` 原样导入一个**全新应用**（`status=completed`、`warnings=[]`），
  发布后实跑"写入 → 换会话召回"两轮，四项整串命中。
- `FINAL_AUDIT.md`：整改前的只读审计（线上图快照、根因 R1–R6、备份可恢复性）。
- `INDEPENDENT_AUDIT.md`：由另一执行体独立完成的只读复核（防自证）。
- `DEEPSEEK_EXECUTION_LOG.md`：CHECKPOINT 1–5，逐段记录改了什么、跑了什么命令、退出码与结果。
- `FINAL_CLOSURE_REPORT.md`：最终报告，逐条回答验收方的十个问题并给出 PASS/FAIL 结论。
- `m3_m4_cross_session.txt`：**整改前**的历史记录（旧 8 节点版本），保留用于对照；
  其中 B 会话答错"柜台下陈年老酒"的原始输出即是本次修复的起点。
- `regression.txt`：完整回归记录 —— 15 个 Dify 容器与 powercontext/ollama 状态、Harbor 9 个容器
  （按 compose 项目标签统计）全部 healthy、Dify `GET /` 307 且 `setup finished`、
  PowerContext `/health` 401（enforced 生效）、20 个插件工具在线。
- `harbor_check.txt`：同机 Harbor 的容器状态，用于说明本交付未干扰既有服务。

### 想改代码节点怎么办

两个代码节点的源码在 `src/`，DSL 里的 `code` 字段是它们的**逐字副本**（DSL 由 `src/build_graph.py` 生成）。
改逻辑的推荐路径：

```bash
cd dify/src
python3 test_extract.py        # 先跑抽取回归
python3 test_pick_logic.py     # 再跑 7 场景离线回归
# 通过后重新生成 DSL，再导入 Dify
python3 build_graph.py
```

这样不需要在 Dify 的代码编辑器里手改，避免"线上改过、仓库没同步"的漂移。