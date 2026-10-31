# 期望输出与判定说明

## 1. 参考运行结果（离线 `qwen2.5:3b`，本交付实测）

```
== 会话 A（新建会话）==
玩家：老陈，你后院那口米缸，我舀了两升米喂鸡。
老陈：你个记仇的，这回轮到我记了。
conversation_id：23a684cc-c5d0-4932-a2ea-9ffba672d4e2

== 会话 B（另一个全新会话，无任何历史消息）==
玩家：老陈，你后院那口米缸还满着吗？
老陈：「老陈，你后院那口米缸，我舀了两升米喂鸡。」——这话我可记着呢，别装傻。
conversation_id：3c7632d9-1abc-454b-9b90-2459c43cdcbc

== 判定 ==
✅ 两次会话的 conversation_id 不同（确为两个独立会话）
✅ 会话 B 的回答包含「喂鸡」——该信息只出现在会话 A，说明跨会话记忆生效

== PowerContext 侧对账 ==
scope 内共有 33 条记忆
  - [agent-note] 客人对老陈说：老陈，你后院那口米缸，我舀了两升米喂鸡。  (artifact=art_...)
  ...

✅ 验收通过：跨会话记忆可复用
```

要点：

- 会话 B 的提问里**没有**"喂鸡"、也没有"舀"，只有"米缸"这个引子。
- 会话 B 是全新的 `conversation_id`，Dify 没有把会话 A 的任何消息带进来。
- 老陈之所以能复述那句话，唯一来源是 PowerContext 里那条由会话 A 写入的记忆。

台词的具体措辞会随模型、温度、记忆内容变化，**不要求逐字一致**，只要求判定项成立。
本次会话 B 之所以是逐字引用，是因为「校对台词」节点判定模型台词没有点到这条旧账，用了确定性兜底
（见 README 第 6 节）；换成更强的模型时，模型自己的台词更容易通过校验，就不会触发兜底。

## 2. 判定项（缺一不可）

| # | 判定项 | 通过标准 | 失败含义 |
| --- | --- | --- | --- |
| 1 | 两个会话独立 | 两次返回的 `conversation_id` 不同且都非空 | 复用同一个会话，不能算跨会话 |
| 2 | 记忆被复用 | 会话 B 回答包含只存在于会话 A 的关键词 | 记忆没被检索到，或根本没写入 |
| 3 | 写入已落库 | `/v1/memory/entries/list` 返回 HTTP 200，且能查到本轮 A 输入的完整 PRANK 文本 | 插件调用了但没真正写进去，或只查到旧记录/相同关键词 |

## 3. 常见失败模式

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `{"code":"invalid_param","message":"user_input is required in input form"}` | Chatflow 里用了自定义 start 变量，而服务 API 只传了 `query` | 起点不定义变量，直接用 `sys.query` |
| `{"code":"app_not_found","message":"App mode is not in the supported list: {'workflow'}"}` | 拿 `/workflows/draft/run` 去跑 advanced-chat | Chatflow 走 `/v1/chat-messages` |
| 工具节点 `status=succeeded` 但输出 `{"ok": false, "error": {"code": "invalid_request"}}` | `pc_remember` 的 `reason` 传了普通字符串 | 不用 `reason` 就整条省略 |
| 回答整句复述玩家原话 | 小模型复读 | 「校对台词」节点会换成中性台词；换更大模型可减少触发 |
| 会话 B 答非所问、完全没提旧账 | 检索没命中（PowerContext 是词面匹配） | 保留 `pc_memory_list` 兜底；或让提问带上话题词（如"米缸"） |
| 老陈把**旧账**硬套到**新事**上 | 兜底相关性阈值过低 | 本交付已把门槛调到"bigram 重合 ≥ 4 且明显强于次优"，见 README 第 6 节 |
| 反复跑同一个素材后，"新事"也能被立刻"回忆" | 上一次跑已经把同样的话写进了记忆 | 换素材（`PRANK` / `FOLLOWUP`），或新建 scope 后再演示 |
| 插件安装报 bad signature | 未签名 + 校验开启 | `.env` 设 `FORCE_VERIFYING_SIGNATURE=false`，生产改用签名 |

## 4. 为什么这样设计验证

"跨会话记忆"最容易造假的地方是用同一个会话连续聊天 —— 那样模型看到的是对话历史，
和 PowerContext 一点关系都没有。因此本脚本（完整验收必须同时设置 DIFY_APP_KEY、PWC_TOKEN、PWC_SCOPE_ID；缺少 PowerContext 凭据时会直接失败，不会跳过落库核验）：

1. 两次请求都把 `conversation_id` 置空，强制 Dify 各建一个会话；
2. 会话 B 的提问刻意绕开记忆中的特征词（只留"米缸"这个引子）；
3. 用只存在于会话 A 的关键词作为判据，并检查它在 PRANK 中、但不在 FOLLOWUP 中；
4. 必须在 PowerContext 侧直接查库，并核对本轮 A 输入的完整 PRANK 文本，形成"写入—存储—检索—使用"的闭环证据。