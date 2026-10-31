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
| PowerContext 仓库集成插件安装成功 | `knqiufan/powercontext:0.0.1`，本地包安装，20 个工具全部注册（不代表已发布到 Dify Marketplace） | `evidence/m2_plugin.txt` |
| 真实调用 PowerContext API | `pc_remember` 写入与服务端 `/v1/memory/entries/list` 对账已留存；`pc_search` 的原始输出未归档，不能仅凭此证据断言检索命中 | `evidence/m2_e2e.txt` |
| Chatflow 可运行 | `dsl/npc-tavern.yml`，8 节点 advanced-chat | 本文件第 6 节 |
| **跨会话记忆复用** | 两个独立 `conversation_id`；第二段记忆只在会话 A 出现过 | `evidence/m3_m4_cross_session.txt` |
| DSL 可重新导入 | 已做"导出 → 全新导入 → 发布 → 运行"回归 | 第 5.4 节 |
| README 足以独立复现 | 第 4 章从零到可跑 | — |
| 无密钥泄露 | DSL 内不含任何凭据；README / `.env.example` 只有占位符 | 第 8 节 |

---

## 1. 体验流程

```
会话 1（新窗口）
  玩家：老陈，你后院那口米缸，我舀了两升米喂鸡。
  老陈：你个记仇的，这回轮到我记了。

会话 2（另开一个全新窗口，无任何历史消息）
  玩家：老陈，你后院那口米缸还满着吗？
  老陈：「老陈，你后院那口米缸，我舀了两升米喂鸡。」——这话我可记着呢，别装傻。
```

会话 2 的提问里没有"喂鸡"、没有"舀"，老陈却把会话 1 那句坦白原样搬了出来 ——
这句话只存在于会话 1 写入 PowerContext 的记忆条目里，不可能来自对话历史。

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

- `powercontext` 容器和 Dify Compose 服务同在 `dify_default` 网络上，插件里填的是**容器名** `http://powercontext:8000`，不走宿主机回环。
- PowerContext 数据库放在**命名卷** `powercontext_data`，不要用宿主机目录绑定挂载（镜像以 uid 10001 运行，宿主机目录权限会对不上）。
- 外部只暴露 `127.0.0.1:18000 -> powercontext:8000`，仅供运维排查。

---

## 3. 版本与依赖

见 [`DEPENDENCIES.md`](DEPENDENCIES.md)。核心版本：

| 组件 | 版本 |
| --- | --- |
| Dify | `1.17.1`（commit `8387590ace4a094de812b7847fc6a4c3a27cd52b`） |
| PowerContext（服务端） | `1.4.0`；可复现源码固定为 tag `powercontext-v1.4.0`，commit `cab054dbf6d86e2311b079388e5158178257def2` |
| PowerContext Dify 插件 | `knqiufan/powercontext:0.0.1` |
| Ollama 插件（离线模型用） | `langgenius/ollama:1.0.3` |
| 离线模型 | `qwen2.5:3b`（1.9 GB） |

---

## 4. 从零复现

以下命令以 Ubuntu 22.04 + Docker 为例。请从竞赛仓库根目录执行，确保当前目录下存在 `dify/`；`192.168.253.128` 换成你自己的 VM IP。后续会切换到 Dify 官方仓库目录，因此先固定交付目录：

```bash
DELIVERY_DIR="$PWD/dify"
test -f "$DELIVERY_DIR/README.md" || { echo "请先切到竞赛仓库根目录" >&2; exit 1; }
```

### 4.0 前置检查

```bash
docker --version && docker compose version
free -m          # 建议 ≥ 7 GB 可用内存
ss -lntp         # 确认 8088 / 8448 / 5003 / 18000 / 11434 未被占用
```

> 如果本机已经跑了 Harbor 或其他占用 80 端口的服务，**不要在 80 端口起 Dify**，按下面用 8088。

### 4.1 构建 PowerContext 镜像（固定源码版本）

```bash
mkdir -p "$HOME/services"
PC_REPO="$HOME/services/powercontext-src"
git clone --depth 1 --branch powercontext-v1.4.0 \
  https://github.com/oceanbase/powercontext.git "$PC_REPO"
EXPECTED_PC_COMMIT="cab054dbf6d86e2311b079388e5158178257def2"
ACTUAL_PC_COMMIT="$(git -C "$PC_REPO" rev-parse HEAD)"
test "$ACTUAL_PC_COMMIT" = "$EXPECTED_PC_COMMIT" || { echo "PowerContext commit 不匹配：$ACTUAL_PC_COMMIT" >&2; exit 1; }
docker build -f "$PC_REPO/docker/Dockerfile" \
  --build-arg POWERCONTEXT_VERSION=1.4.0 \
  -t powercontext:1.4.0 "$PC_REPO"
```

固定 tag 和 commit，避免从未固定的 master 构建。官方 Dify 插件打包说明见 [PowerContext v1.4.0 integrations/dify/README.md](https://github.com/oceanbase/powercontext/blob/powercontext-v1.4.0/integrations/dify/README.md)。

**历史镜像溯源边界**：VM 中现存 `powercontext:1.4.0` 镜像没有 OCI revision 标签，因此不能仅凭镜像证明它当时由上述 commit 构建。上述 tag/commit 是本交付物提供的可复现构建来源，不冒充历史构建证明。

### 4.2 启动 Dify 1.17.1

```bash
DIFY_REPO="$HOME/services/dify"
git clone --depth 1 --branch 1.17.1 https://github.com/langgenius/dify.git "$DIFY_REPO"
EXPECTED_DIFY_COMMIT="8387590ace4a094de812b7847fc6a4c3a27cd52b"
test "$(git -C "$DIFY_REPO" rev-parse HEAD)" = "$EXPECTED_DIFY_COMMIT" || { echo "Dify commit 不匹配" >&2; exit 1; }
cd "$DIFY_REPO/docker"
cp .env.example .env
```

**不要用本交付目录的 `dify/.env.example` 覆盖官方 `docker/.env`**：它只是补充覆盖项，不是 Dify 完整环境文件。将其中变量合并到官方 `.env`，再执行下面的 Compose 启动；初次启动网络创建后，核对实际 CIDR 并更新 SSRF allowlist：

```bash
COMPOSE_PROJECT_NAME=dify
EXPOSE_NGINX_PORT=8088
EXPOSE_NGINX_SSL_PORT=8448
EXPOSE_PLUGIN_DEBUGGING_PORT=127.0.0.1:5003
SSRF_PROXY_ALLOW_PRIVATE_IPS=172.20.0.0/16
DIFY_AGENT_LOCAL_SANDBOX_AUTH_TOKEN="$(openssl rand -hex 32)"
FORCE_VERIFYING_SIGNATURE=false
chmod 600 .env
```

本次 VM 的 `dify_default` 实测网段为 `172.20.0.0/16`。其他环境请先启动 Compose 网络，再用 `docker network inspect dify_default` 读取真实 CIDR，并把 `SSRF_PROXY_ALLOW_PRIVATE_IPS` 收窄到该网段；不要直接放行整个 `172.16.0.0/12`。

```bash
docker compose up -d
docker compose ps

# 用真实 Docker subnet 更新 SSRF allowlist，避免放行过大的私网范围。
DIFY_SUBNET="$(docker network inspect dify_default --format '{{(index .IPAM.Config 0).Subnet}}')"
sed -i "s|^SSRF_PROXY_ALLOW_PRIVATE_IPS=.*|SSRF_PROXY_ALLOW_PRIVATE_IPS=$DIFY_SUBNET|" .env
docker compose up -d --no-deps ssrf_proxy
echo "Dify network: $DIFY_SUBNET"
```

本次验收为 15 个常驻服务运行；`dify-init_permissions-1` 是一次性权限初始化容器，完成后 `Exited (0)` 属正常状态，不计为故障。

浏览器打开 `http://<VM_IP>:8088/install` 完成管理员初始化（邮箱 + 密码）。

> Dify 1.17 的登录接口要求密码做 Base64 再提交，这是前端行为，用浏览器访问无需关心；用脚本调 `/console/api/login` 时记得先 Base64。

### 4.3 启动 PowerContext 服务

```bash
PC_RUNTIME_DIR="$HOME/services/powercontext-runtime"
install -d -m 700 "$PC_RUNTIME_DIR"
PC_ENV="$PC_RUNTIME_DIR/powercontext.env"
TOKEN="$(openssl rand -hex 32)"
sed "s|^POWERCONTEXT_SERVER_AUTH_TOKEN=.*|POWERCONTEXT_SERVER_AUTH_TOKEN=$TOKEN|" \
  "$DELIVERY_DIR/powercontext.env.example" > "$PC_ENV"
chmod 600 "$PC_ENV"

docker run -d --name powercontext \
  --network dify_default \
  --restart unless-stopped \
  -p 127.0.0.1:18000:8000 \
  -v powercontext_data:/data \
  --env-file "$PC_ENV" \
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

插件源码在 PowerContext 仓库的 `integrations/dify/plugin/`。**必须使用 Dify Plugin CLI 打包，不要手工 zip**。从 PowerContext 仓库根目录执行官方说明中的命令：

```bash
cd "$PC_REPO"
mkdir -p .artifacts/dify
dify plugin package integrations/dify/plugin \\
  -o .artifacts/dify/powercontext-0.0.1.difypkg
```

如尚未安装 `dify` 命令，先安装与 Dify Plugin Daemon 兼容的官方 Dify Plugin CLI。这里的 `dify` 是插件打包 CLI，不是 `difyctl`。PowerContext v1.4.0 的官方构建与校验步骤见 [integrations/dify/README.md](https://github.com/oceanbase/powercontext/blob/powercontext-v1.4.0/integrations/dify/README.md)。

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
  -p 127.0.0.1:11434:11434 -v ollama_data:/root/.ollama \
  ollama/ollama@sha256:b2f0122c476bc9fe7ce679d8bb4bd555351e25e2554eefb156f61cb0a89cf429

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

Dify 控制台 → 工作室 → 创建空白应用 → **导入 DSL 文件** → 选择 `$DELIVERY_DIR/dsl/npc-tavern.yml`。

导入后：

1. 打开应用 → 画布上「老陈开口」节点 → 右上角模型下拉框，选 `qwen2.5:3b`（离线）或你刚配的在线模型；
2. 「翻账本」「按话题检索」「记下这一笔」三个工具节点 → 确认凭据里选的是 4.5 配的那份（`is_team_authorization: true` 时会自动用团队凭据）；
3. 点「发布」。

### 4.8 建 API Key

应用 → 访问 API → 创建 API 密钥，得到 `app-xxxxxxxx`。
（也可以直接在浏览器里对话，下面的脚本只是为了让验证可自动化。）

---

## 5. 验证跨会话记忆

### 5.1 一键脚本

**在 VMware Ubuntu VM 内执行**。PowerContext 的 18000 端口仅绑定 VM 的 `127.0.0.1`，从 Windows 直接运行时 `127.0.0.1` 会指向 Windows 本机。

```bash
export DIFY_HOST=http://127.0.0.1:8088
export DIFY_APP_KEY=app-xxxxxxxxxxxxxxxx
export PWC_HOST=http://127.0.0.1:18000
export PWC_TOKEN="$(sed -n 's/^POWERCONTEXT_SERVER_AUTH_TOKEN=//p' "$HOME/services/powercontext-runtime/powercontext.env")"
export PWC_SCOPE_ID=scp_xxxxxxxxxxxxxxxxxxxxxxxx
bash "$DELIVERY_DIR/examples/verify-cross-session.sh"
```

完整验收必须设置 `DIFY_APP_KEY`、`PWC_TOKEN` 和 `PWC_SCOPE_ID`。脚本检查两次 HTTP 200、两个不同的 `conversation_id`、B 轮回答包含 A 轮独有关键词，以及 PowerContext 中存在本轮 A 输入的完整文本；缺少任何一项均失败，不会静默跳过落库对账。

脚本做的事：

1. 会话 A：`conversation_id` 传空串（= 新建会话），说一段恶作剧；
2. 记录 A 的 `conversation_id`；
3. 会话 B：**再次传空串**，即另开一个全新会话，只提"米缸"；
4. 打印两段 `conversation_id` 并断言不相等；
5. 断言 B 的回答里出现了只在 A 出现过的词（默认 `喂鸡`）；
6. 必须用 `PWC_TOKEN` / `PWC_SCOPE_ID` 去 PowerContext 侧查库，并核对本轮 A 输入的完整文本；HTTP 非 200、响应结构异常或未找到完整文本均判失败。

素材可用环境变量换掉：`PRANK`、`FOLLOWUP`、`EXPECT_KEYWORD`。
**注意**：`EXPECT_KEYWORD` 不能出现在 `FOLLOWUP` 里，否则判定不成立（脚本会直接报错拦住）。

### 5.2 手工验证

```bash
KEY=app-xxxxxxxxxxxxxxxx

# 会话 A
curl -s -X POST "$DIFY_HOST/v1/chat-messages" \
  -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d '{"inputs":{},"query":"老陈，你后院那口米缸，我舀了两升米喂鸡。","response_mode":"blocking","conversation_id":"","user":"player-001"}'

# 会话 B：注意 conversation_id 仍然是空串，Dify 会再建一个独立会话
curl -s -X POST "$DIFY_HOST/v1/chat-messages" \
  -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d '{"inputs":{},"query":"老陈，你后院那口米缸还满着吗？","response_mode":"blocking","conversation_id":"","user":"player-001"}'
```

### 5.3 判定标准

**完整通过**需要同时满足：

1. 两次返回的 `conversation_id` 均非空且不同；
2. 会话 B 的提问不含判定关键词，但回答包含只存在于会话 A 输入中的关键词；
3. PowerContext `/v1/memory/entries/list` 返回 HTTP 200，且能查到本轮 A 输入的完整文本，而不是仅查到旧记录或相同关键词。

```bash
curl -s -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d "{\"scope_id\":\"$SCOPE\",\"limit\":30}" \
  http://127.0.0.1:18000/v1/memory/entries/list
```

### 5.4 DSL 可重新导入

把 `dsl/npc-tavern.yml` 在一个干净的 Dify 里重新导入，应满足：

- 导入返回 `status: completed`，并且 `warnings` 为空；
- 8 个节点齐全：start / pc_memory_list / pc_search / code(整理账本) / llm / code(校对台词) / pc_remember / answer；
- 依赖声明里带 `knqiufan/powercontext:0.0.1@4dbd70e…`；
- 发布后可正常跑通第 5 章。

---

## 6. Chatflow 内部逻辑

节点顺序（`dsl/npc-tavern.yml`）：

| # | 节点 | 类型 | 作用 |
| --- | --- | --- | --- |
| 1 | 玩家发言 | start | 取 `sys.query` |
| 2 | 翻账本 | tool `pc_memory_list` | 取最近 15 条记忆（兜底召回） |
| 3 | 按话题检索 | tool `pc_search` | 按当前话题检索 6 条（相关性召回） |
| 4 | 整理账本 | code | 合并两路结果、去重、去掉第一人称前缀，输出 `- 客人说：「…」` 清单 |
| 5 | 老陈开口 | llm | 按人设生成台词 |
| 6 | 校对台词 | code | **确定性兜底**（见下） |
| 7 | 记下这一笔 | tool `pc_remember` | 把本轮内容写回 PowerContext |
| 8 | 老陈说 | answer | 输出 `reply` |

为什么两路检索：PowerContext 1.4.0 的 `text` 检索是**精确词**匹配（"灯笼"能命中含"灯笼"的条目，
但"打二两酒"这种泛问只能命中字面对应条目）。`pc_search` 负责"顺着话题想起来"，
`pc_memory_list` 保证即使话题没命中也有账本可翻。

### 确定性兜底（「校对台词」节点）

小参数模型（1.5B/3B）在中文角色扮演上容易整句复述玩家原话、或答非所问。该节点用纯规则校验，
只做"纠错"，不生成内容：

1. **相关性判定**：把账本每条记忆和玩家这句话都切成 2 字片段（bigram），统计重合片段数。
   只有当最好的一条记忆重合 **≥ 4 个片段**、并且**明显强于次优**（差值 ≥ 2）时，才认为"对上了这条旧账"。
   这个门槛能挡住"老陈 / 那坛 / 柜台"这类到处都有的高频片段造成的误判。
2. **复读判定**：台词与玩家原话字符重合 ≥ 70%（或互相包含）视为复读。
3. **处理**：
   - 对上了旧账、但台词完全没点到它（与该记忆的 bigram 重合 < 3）→ 换成
     `「<那条记忆>」——这话我可记着呢，别装傻。`
   - 复读且没对上旧账 → 换成不接话的中性台词 `你这话说的，我一时没听明白，再说一遍。`
   - 其余情况：保留模型自己的台词。

这样保证三件事：不出现复读、不出现"记忆明明有却答非所问"、也不会把**新发生的事**硬套到旧账上
（玩家第一次说的事，账本里还没有，`strong` 不成立，模型自由发挥）。
记忆的写入与检索逻辑完全不受影响 —— 换成更强的模型时，模型自己的台词更容易通过校验，兜底自然不再触发。

### 记忆写入

`pc_remember` 写入 `kind=agent-note`，文本形如 `客人对老陈说：<本轮玩家原话>`。
写入后可在 PowerContext `/v1/memory/entries/list` 看到对应 `artifact_id`，便于对账。

> `pc_remember` 的 `reason` 参数如果不用就**整条省略**（它要求是一个 JSON 编码的文本值，
> 传普通字符串会得到 `{"code":"invalid_request","message":"Parameters do not match this tool's public contract."}`）。
> 我们在生成 DSL 时踩过这个坑，最终 DSL 里没有 `reason` 字段。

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
   `server_url` / `api_token` / `scope_id` 存在 Dify 的凭据表里；`.env.example` 和 `powercontext.env.example` 都只有占位符。前者是 Dify 官方 `.env` 的补充覆盖项，不是完整文件；后者是 PowerContext 容器环境模板。
2. **插件签名**。`FORCE_VERIFYING_SIGNATURE=false` 只适合本地开发。生产请用 Dify 官方签名工具：

   ```bash
   dify signature generate -f kp            # 生成密钥对
   dify signature sign -f <private.pem> -i <plugin.difypkg>   # 生成 .difypkg.sig
   # 把公钥配到 plugin_daemon 的环境变量（THIRD_PARTY_SIGNATURE_VERIFICATION_ENABLED / PUBLIC_KEYS）
   ```
3. **SSRF**。Dify 的 ssrf_proxy 默认拦截私网地址，访问同网络的 `powercontext` 必须设置
   `SSRF_PROXY_ALLOW_PRIVATE_IPS`。读取 `dify_default` 的实际 subnet 后只放行该 CIDR（本次 VM 为 `172.20.0.0/16`）；不要放行整个 `172.16.0.0/12`，更不要写 `0.0.0.0/0`。
4. **PowerContext 鉴权**。`POWERCONTEXT_SERVER_ACCESS_MODE=enforced` + 64 位 hex token；
   token 只存在 `chmod 600` 的环境文件和 Dify 凭据里。
5. **端口暴露**。PowerContext 只绑 `127.0.0.1:18000`，不对公网开放。
6. **模型 API Key** 只进 Dify 凭据或 `docker/.env`（该文件不应入库）。

---

## 9. 已知限制

- **离线小模型的台词质量**：3B 在 4 核 CPU 上单轮约 10–30 s，且措辞偶尔生硬。兜底节点保证了
  "不会答错记忆"，但台词的自然度仍取决于模型；接在线 API 会明显改善。
- **检索是词面匹配**：PowerContext 1.4.0 未配置 embedding 时 `text` 模式按词命中，
  同义改写（说"灯笼"查"灯"）可能召回不到，故流程里保留 `pc_memory_list` 兜底。
- **scope 是共享的**：本交付物用同一个 scope 累积记忆，反复测试会让账本里堆满历史条目，
  再拿同样的话去演示时，"新事"会被上一次的同款记忆干扰。两个规避办法：
  1. 每次演示换一个**独一无二的素材**（见 `examples/verify-cross-session.sh` 的 `PRANK` / `FOLLOWUP`）；
  2. 演示前新建一个 scope，把插件凭据的 `scope_id` 换过去。
     注意：本机的 PowerContext 1.4.0 在默认配置下 `POST /v1/scopes` 返回
     `422 invalid_access_request`，如需服务端建 scope 请查阅 PowerContext 文档确认 access 配置。
- **单机部署**：全部组件跑在一台 4C/8G 的虚拟机上，未做高可用；内存吃紧时，"拉模型 + 推理"并发会让机器短暂卡顿，建议串行操作。

---

## 10. 目录结构

```
dify/
├── README.md                       # 本文件
├── DEPENDENCIES.md                 # 依赖与版本清单
├── .gitattributes                   # 固定脚本/文本文件使用 LF，兼容 Windows + WSL
├── .env.example                    # Dify 官方 .env 的补充覆盖项（不是完整 .env）
├── powercontext.env.example        # PowerContext 服务端环境模板（仅占位符）
├── dsl/
│   └── npc-tavern.yml              # Chatflow DSL，可直接导入 Dify 1.17
├── examples/
│   ├── verify-cross-session.sh     # 跨会话记忆自动验收脚本
│   └── expected-output.md          # 期望输出与判定说明
└── evidence/
    ├── m1_runtime.txt              # M1：Dify 容器/端口/HTTP 自检
    ├── m2_plugin.txt               # M2：插件与 20 个工具注册结果
    ├── m2_e2e.txt                  # M2：pc_remember 写入及服务端落库对账（未留存 pc_search 原始输出）
    ├── m3_m4_cross_session.txt     # M3/M4：两段独立会话 + 记忆对账
    ├── regression.txt              # 完整回归：容器/HTTP/插件/Harbor/可复现性
    ├── harbor_check.txt            # 同机 Harbor 未受影响的检查记录
    ├── final_runtime_recheck.txt   # 2026-10-31：运行时、端口、网络及 Harbor 复核
    └── delivery_static_checks.txt  # 修订后脚本与 DSL 静态检查
```

---

## 11. 证据说明

`evidence/` 下包含部署当场抓取的原始输出和后续审计记录；各文件标明时间或证据边界，不将后续说明冒充为原始日志：

- `m1_runtime.txt`：`docker ps` 全量、HTTP 状态码、监听端口。
- `m2_plugin.txt`：插件安装结果与 20 个 `pc_*` 工具名单。
- `m2_e2e.txt`：探针工作流元数据记录 `start → pc_remember → pc_search → end`；归档原始片段保留了 `pc_remember` 输出和 PowerContext `/v1/memory/entries/list` 对账，**没有保留 `pc_search` 节点原始输出/命中分数**。因此该证据独立证明写入与落库，不单独作为 `pc_search` 命中证明。
- `m3_m4_cross_session.txt`：会话 A / B 的原始问题、老陈的回答、两个不同的 `conversation_id`、
  成品 DSL 往返导入结果，以及本次素材对应的 PowerContext 记忆条目。
- `regression.txt`：完整回归记录 —— 15 个 Dify 容器与 powercontext/ollama 状态、Harbor 9 个容器
  （按 compose 项目标签统计）全部 healthy、Dify `GET /` 307 且 `setup finished`、
  PowerContext `/health` 401（enforced 生效）、20 个插件工具在线，
  以及**换一组全新素材**后跨会话记忆仍可复现（`REPEAT_EXIT=0`）。
- `harbor_check.txt`：同机 Harbor 的 9 个容器状态，用于说明本交付未干扰既有服务。
- `final_runtime_recheck.txt`：2026-10-31 再次核验 Dify install HTTP 200、setup finished、15 个 Dify 容器、PowerContext healthy、enforced 未授权请求返回 401、Harbor 9 个容器及 Docker 网络网段。
- `delivery_static_checks.txt`：修订后脚本的 bash 语法与缺少凭据时 fail-closed 测试，以及 DSL 8 节点 / 7 条边类型一致性检查。修订后脚本尚未进行新一轮完整在线 E2E；历史完整 E2E 见 `regression.txt`。