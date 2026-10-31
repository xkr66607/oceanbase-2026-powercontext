# 依赖与版本清单

本交付物在下列版本上完成并验证（2026-10-30）。

## 运行时环境

| 项 | 版本 / 规格 |
| --- | --- |
| 操作系统 | Ubuntu 22.04.5 LTS |
| CPU / 内存 | 4 vCPU / 7.7 GiB RAM（另 3.8 GiB swap） |
| 磁盘 | 根分区 59 GB，其中约 24 GB 空闲 |
| Docker | 24.x（含 buildx） |
| Docker Compose | v2（`docker compose`） |
| Python（宿主机，仅脚本用） | 3.10.12 |

## 服务端组件

| 组件 | 版本 | 说明 |
| --- | --- | --- |
| Dify | `1.17.1` | commit `8387590ace4a094de812b7847fc6a4c3a27cd52b` |
| Dify compose 服务数 | 16 | 15 个常驻 running + `dify-init_permissions-1` 一次性 Exited(0) |
| PostgreSQL | Dify 官方 compose 内置版本 | 容器 `dify-db_postgres-1` |
| Redis | Dify 官方 compose 内置版本 | 容器 `dify-redis-1` |
| Weaviate | `cr.weaviate.io/semitechnologies/weaviate:1.39.2` | 拉取失败时用 `docker.m.daocloud.io` 镜像源再 `docker tag` |
| Dify sandbox | Dify 官方 compose 内置版本 | 代码节点运行环境（`dify-sandbox` + `local_sandbox`） |
| PowerContext | `1.4.0` | 镜像 `powercontext:1.4.0`（678 MB），由仓库 `docker/Dockerfile` 构建 |

### PowerContext 镜像构建

```bash
docker build -f docker/Dockerfile \
  --build-arg POWERCONTEXT_VERSION=1.4.0 \
  -t powercontext:1.4.0 .
```

- 构建上下文为 **仓库根目录**（Dockerfile 需要 `pyproject.toml`、`uv.lock`、`src/`）。
- `POWERCONTEXT_VERSION` 为**必填**构建参数；Dockerfile 内通过 `SETUPTOOLS_SCM_PRETEND_VERSION` 注入版本。
- builder 阶段：`python:3.11-slim-bookworm` + `astral/uv:0.10.12`；运行阶段以 uid `10001` 运行，数据目录 `/data`。

## Dify 插件

| 插件 | 标识 | 说明 |
| --- | --- | --- |
| PowerContext | `knqiufan/powercontext:0.0.1@4dbd70e19f610b0ef87469eef25ddce9975301139013406f830c23f380a3dbb7` | 官方插件，`python` runner，HTTP 传输；注册 **20 个**工具 |
| Ollama | `langgenius/ollama:1.0.3@1086758302d98263d5b7881de8ba95fc219351fdf97831d18a7807378674d203` | 离线模型接入；凭据为**模型级** |

### PowerContext 插件注册的 20 个工具

```
pc_search              pc_remember            pc_memory_list        pc_memory_get
pc_memory_state        pc_memory_revise       pc_memory_retire      pc_prepare_context
pc_capture_source      pc_handoff_activate    pc_handoff_prepare    pc_handoff_finalize
pc_handoff_commit      pc_handoff_continue    pc_experience_generate pc_experience_get
pc_skill_generate      pc_skill_get           pc_review_list        pc_review_get
```

本交付物实际使用其中 3 个：`pc_memory_list`、`pc_search`、`pc_remember`。

## 模型

| 方案 | 模型 | 说明 |
| --- | --- | --- |
| 离线（默认） | `qwen2.5:3b` | Ollama 本地推理，1.9 GB；4 vCPU 上单轮 10–30 s |
| 离线（轻量） | `qwen2.5:1.5b` | 986 MB；1.5B 在中文角色扮演上明显不稳，仅建议做连通性验证 |
| 在线（可选） | DeepSeek / 通义千问 / Kimi 等 | 通过 `langgenius/openai_api_compatible` 接入，只改模型下拉框 |

## 端口

| 端口 | 用途 | 暴露范围 |
| --- | --- | --- |
| 8088 | Dify Web / API（`EXPOSE_NGINX_PORT`） | 0.0.0.0 |
| 8448 | Dify WebSocket | 0.0.0.0 |
| 5003 | Dify 另一入口（compose 默认） | 0.0.0.0 |
| 18000 | PowerContext HTTP（映射到容器 8000） | **127.0.0.1 仅本机** |
| 11434 | Ollama（映射同上） | **127.0.0.1 仅本机** |

## 关键环境变量

见 [`.env.example`](.env.example)。其中三项必须注意：

1. `SSRF_PROXY_ALLOW_PRIVATE_IPS` —— 不放行私有网段，Dify 的 ssrf_proxy 会拦截到 `powercontext` 的请求。
2. `DIFY_AGENT_LOCAL_SANDBOX_AUTH_TOKEN` —— 1.17 新增，为空会导致 `local_sandbox` 起不来。
3. `FORCE_VERIFYING_SIGNATURE` —— 本地未签名插件需要设 `false`；生产应改用签名机制。

## `SECRET_KEY` 说明

Dify 的 `docker/.env` 里 `SECRET_KEY=` 默认为空是**官方设计**：首次启动时密钥会自动生成并持久化到
`docker/volumes/app/storage/.dify_secret_key`，不要手工填一个随机值去覆盖，否则已加密的数据会解不开。