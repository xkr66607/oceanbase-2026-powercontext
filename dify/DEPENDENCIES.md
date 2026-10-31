# 依赖与版本清单

本文件区分 2026-10-31 VM 运行时实测值、仓库中可复现的源码锁定项，以及目前无法从历史镜像证明的事项。资源指标是采样值，不是固定容量承诺。

## 1. VM 运行环境（2026-10-31 实测）

| 项 | 实测值 |
| --- | --- |
| 操作系统 | Ubuntu 22.04.5 LTS |
| CPU / 内存 | 4 vCPU / 7.7 GiB RAM |
| Swap | 3.8 GiB；本次采样未使用 |
| 根分区 | 59 GiB，总可用约 13 GiB（约 77% 已用） |
| Docker Engine | 29.7.2，build a7dcaa6 |
| Docker Compose | v5.5.0 |
| 宿主机 Python | 3.10.12（跨会话验收脚本用） |
| Dify Docker 网络 | dify_default，172.20.0.0/16 |
| 当前可用内存 | 本次采样约 3.9 GiB |

## 2. Dify 服务

| 项 | 版本 / 实测值 |
| --- | --- |
| Dify | 1.17.1 |
| Dify Git commit | 8387590ace4a094de812b7847fc6a4c3a27cd52b |
| Compose 容器 | 15 个常驻服务运行；init_permissions 一次性容器 Exited (0) |
| Plugin Daemon 镜像 | langgenius/dify-plugin-daemon:0.6.10-local |
| PostgreSQL | Dify 官方 Compose 内置，容器健康 |
| Redis | Dify 官方 Compose 内置，容器健康 |
| Weaviate | cr.weaviate.io/semitechnologies/weaviate:1.39.2 |
| Sandbox | dify-sandbox 与 dify-local_sandbox，容器健康 |
| 初始化状态 | /console/api/setup 返回 step=finished |

固定复现 Dify：

    git clone --depth 1 --branch 1.17.1 https://github.com/langgenius/dify.git
    cd dify
    git rev-parse HEAD
    # 预期：8387590ace4a094de812b7847fc6a4c3a27cd52b

## 3. PowerContext Server

| 项 | 实测 / 锁定值 |
| --- | --- |
| 服务端版本 | 1.4.0 |
| 本地镜像 | powercontext:1.4.0 |
| VM 镜像 ID | sha256:cf72b796f53104d558eced0ede5afff7f19bb56c64beb6fccf3aa98da2aa646e |
| 容器状态 | running / healthy |
| 宿主机端口 | 127.0.0.1:18000 -> 容器 8000 |
| 数据卷 | powercontext_data |
| 鉴权 | POWERCONTEXT_SERVER_ACCESS_MODE=enforced |

### 可复现源码锁定

| 项 | 值 |
| --- | --- |
| 官方仓库 | https://github.com/oceanbase/powercontext |
| Tag | powercontext-v1.4.0 |
| Tag commit | cab054dbf6d86e2311b079388e5158178257def2 |
| Dockerfile | docker/Dockerfile |
| 构建参数 | POWERCONTEXT_VERSION=1.4.0 |

固定构建：

    git clone --depth 1 --branch powercontext-v1.4.0 https://github.com/oceanbase/powercontext.git
    cd powercontext
    test "$(git rev-parse HEAD)" = "cab054dbf6d86e2311b079388e5158178257def2"
    docker build -f docker/Dockerfile --build-arg POWERCONTEXT_VERSION=1.4.0 -t powercontext:1.4.0 .

**溯源限制**：当前 VM 中的 PowerContext 镜像没有 OCI revision 标签；历史构建没有留存可核对的源码 SHA。因此不能声称当前镜像一定由上述 commit 构建。上面的 tag/commit 是本交付物给出的固定复现来源。

## 4. Dify PowerContext 插件

| 项 | 实测值 |
| --- | --- |
| 插件 ID | knqiufan/powercontext |
| 插件版本 | 0.0.1 |
| 插件唯一标识 | knqiufan/powercontext:0.0.1@4dbd70e19f610b0ef87469eef25ddce9975301139013406f830c23f380a3dbb7 |
| 注册工具数 | 20 |
| 兼容边界 | Dify 1.17.1 / Plugin Daemon 0.6.10-local |

工具列表：

    pc_search              pc_remember            pc_memory_list        pc_memory_get
    pc_memory_state        pc_memory_revise       pc_memory_retire      pc_prepare_context
    pc_capture_source      pc_handoff_activate    pc_handoff_prepare    pc_handoff_finalize
    pc_handoff_commit      pc_handoff_continue    pc_experience_generate pc_experience_get
    pc_skill_generate      pc_skill_get           pc_review_list        pc_review_get

本 Chatflow 使用 pc_memory_list、pc_search、pc_remember。该插件源码来自 PowerContext 仓库 v1.4.0 的 experimental Dify integration；本地安装成功不等同于 Dify Marketplace 已发布，Marketplace 发布者与维护策略是独立事项。

### 插件构建方式

PowerContext 官方 v1.4.0 集成说明要求从仓库根目录用 Dify Plugin CLI 打包：

    dify plugin package integrations/dify/plugin -o .artifacts/dify/powercontext-0.0.1.difypkg

不要手工 zip。Dify Plugin CLI 是独立工具，不等同于 difyctl。VM 本次审计时没有检测到 dify CLI 命令；如需从源码重新打包，应单独安装与 0.6.10-local daemon 兼容的官方 CLI。官方构建与测试说明：
https://github.com/oceanbase/powercontext/blob/powercontext-v1.4.0/integrations/dify/README.md

## 5. Ollama 与模型

| 项 | 实测值 |
| --- | --- |
| 容器镜像 | ollama/ollama:latest |
| Repo digest | ollama/ollama@sha256:b2f0122c476bc9fe7ce679d8bb4bd555351e25e2554eefb156f61cb0a89cf429 |
| 容器内 CLI | 0.40.13 |
| 模型 | qwen2.5:3b |
| 模型用途 | 离线 NPC 对话 |

Ollama 宿主机端口绑定 127.0.0.1:11434；Dify 插件通过 Docker 网络访问 http://ollama:11434。

## 6. 端口与网络边界

| 宿主机端口 | 用途 | 当前绑定 |
| --- | --- | --- |
| 8088 | Dify Web / API HTTP | 0.0.0.0 |
| 8448 | Dify HTTPS | 0.0.0.0 |
| 5003 | Dify Plugin Debugging | 0.0.0.0（本次实测；复现模板建议仅本机开放） |
| 18000 | PowerContext HTTP | 127.0.0.1 |
| 11434 | Ollama HTTP | 127.0.0.1 |

Dify Docker 网络实测为 172.20.0.0/16。SSRF allowlist 应只放行当前 Dify Compose 网络 CIDR；不要放行整个 172.16.0.0/12，更不能设为 0.0.0.0/0。

## 7. 环境文件说明

- .env.example：Dify 官方 docker/.env 的补充覆盖项，不是完整配置文件；先复制 Dify 官方 .env.example，再合并这里的配置。
- powercontext.env.example：PowerContext Server 环境模板。真实 token 必须替换占位符，并存放在仓库外、权限为 600 的文件中。
- Dify App API Key、PowerContext token、scope_id 及在线模型 API Key 不得写入仓库、DSL 或证据文件。
- Dify SECRET_KEY 留空是官方首次启动流程的一部分，由 Dify 自动生成并持久化；不要手动覆盖现有实例的 SECRET_KEY。
- FORCE_VERIFYING_SIGNATURE=false 仅适用于本地开发/未签名插件验收；生产环境应启用签名校验。

## 8. 运行状态与证据边界

2026-10-31 复核时，15 个 Dify 常驻容器、PowerContext 与 Ollama 均处于运行状态；Dify API、PostgreSQL、Redis、Sandbox 及 PowerContext 健康。Harbor 9 个容器仍健康。

M2 原始证据 m2_e2e.txt 留存 pc_remember 输出和 /v1/memory/entries/list 对账，但没有留存 pc_search 节点的原始输出或命中分数；因此不能把该文件单独描述为 pc_search 命中证明。M3/M4 的独立会话复用结果另见 evidence/m3_m4_cross_session.txt 与 evidence/regression.txt。
