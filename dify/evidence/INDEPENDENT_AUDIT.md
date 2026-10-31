# 独立只读复核报告（INDEPENDENT_AUDIT）

- **审核时间**：2026-10-31 11:48–11:59（Asia/Shanghai）；最终快照 11:58
- **审核执行体**：独立审核员（非整改执行体），只读复核
- **审核对象**：
  - Dify 1.17.1，`http://192.168.253.128:8088`，应用「老陈的酒馆」`c228d7fa-c9a5-4071-8ae0-e0329927ff0e`（advanced-chat）
  - PowerContext 1.4.0，`http://127.0.0.1:18000`，scope `scp_11jkzk20vg44thgpwz16hywjrc`
  - 本地交付目录 `D:\OceanBase-2026\powercontext\dify\`（README / DSL / examples / evidence）
  - 验收结果 `D:\OceanBase-2026\.pcfix\acceptance_result.json`（与 VM `/home/xkr/work/fix/acceptance_result.json` 同哈希）
  - VM 备份目录 `~/services/dify/evidence/backups/`
- **审核方式**：Console API 只读 GET（draft / export）、Dify PostgreSQL 只读 SELECT（messages / workflow_runs / workflow_node_executions / workflows / apps）、PowerContext 只读 list/search、备份 JSON 只读解析、本地文件静态审查。
- **未做**：未发起任何新的 `/v1/chat-messages` 请求（避免制造新记忆）；未修改 Dify 图/应用/记忆/容器/配置；未登录、未改密码；未做 git 操作；未输出任何密钥/密码/Token 明文（PowerContext Token 仅在 VM 本机 shell 变量中用于 Bearer 鉴权，未落盘、未打印）。
- **结论**：**PASS_WITH_ISSUES**（无阻断项；核心功能与验收结果经独立证据为真，但断言强度、文档准确性、测试数据污染与备份覆盖存在重要/次要问题）

---

## 一、逐项结论

| # | 检查项 | 结果 | 证据（命令 / 文件 + 关键输出） |
| --- | --- | --- | --- |
| 1 | 线上已发布图 vs 本地 `dify/dsl/npc-tavern.yml` | **PASS** | `GET /console/api/apps/<id>/export?include_secret=false` 的 `data` SHA256=`16dddf20…0198`（26,244 字符）；本地 `dsl/npc-tavern.yml` SHA256=`16dddf20…0198`（28,449 B，**完全一致**）。草稿与发布图逐字段比对：9 节点/9 边，节点 id 集合相等，code/prompt/tool_parameters/cases/variables/outputs **全部 0 差异**；节点 id：`n_start,n_search,n_ctx,n_pick,n_llm,n_code,n_gate,n_remember,answer`。关键参数：`pc_search.limit=8`、`pc_memory_list.limit=100,include_inactive=false`、`pc_remember.kind=agent-note,text=n_code.memory`。**注**：审核开始（11:48:32）时本地该文件仍是旧的 16,317 B/8 节点版，审核期间被替换为最终 28,449 B 版（mtime 11:48:11）；最终态已按哈希核对通过。 |
| 2 | 验收结果是否真实（6 个 conversation_id） | **PASS** | `acceptance_result.json` 实际含 **6** 个会话（A/B/C/D/E_A/E_B，任务描述写“5 个”不准确）。Dify `messages` 表逐条核对：6 个 conversation_id 均存在，`msg_id` 与 JSON 完全一致，answer 逐字一致，创建时间（UTC）与 JSON 的 `secs` 间隔吻合：A 03:45:14、B 03:45:48、C 03:46:27、D 03:46:35、E_A 03:46:55、E_B 03:47:23。`workflow_run_id` 全部指向已发布版本 `baf42da0-8c8d-4792-96f0-9cffe6391925`（03:45:10 UTC 发布）；`workflow_node_executions` 显示 A 执行了 `n_start→n_search→n_ctx→n_pick→n_llm→n_code→n_gate→n_remember→answer`（9 节点），D 执行到 `n_gate` 后直接 `answer`（无 `n_remember`）。PowerContext 中 A 的 `来源会话=b8a4de45-…` 条目 `art_d442543f29c946ecaeff36555dbabfe5` 与 JSON 的 `A_mem.memory_id` 完全一致；E_A 的 `来源会话=c7db2dd7-…` 条目存在；B/C/D/E_B 的 conv_id 未写入记忆（符合门控预期）。 |
| 3 | 测试数据污染 | **PASS_WITH_ISSUES** | 当前 scope 共 **49 条**（`next_cursor=null`，未分页）。以 `？/?/吗` 结尾 **13 条**，含问号/“吗” **14 条**；`【托付】` 结构化 **8 条**（其中 4 条无 `记录时间=` 的旧条目）；完全重复文本 **5 组、额外 8 份**（如“灯笼还亮着吗？”×4、“乌龟…上周三晚上”×3、“酱缸还在用吗？”×2）。关键词：桂花酒 6、乌龟 7、酱缸 4、黄铜罗盘 1、“测试账本” 1。**演示影响**：唯一素材（如 A 的罗盘）不受影响；但按 `n_pick` 的 `tuofu_latest` 逻辑（`记录时间` 降序）**推算**，不做新写入、直接问“我之前托你保管的东西”会选中最新一条 = 桂花酒（034722），不是罗盘（该点未另发聊天验证，以免写入新记忆）；问灯笼/乌龟时 7 条版本互相矛盾（“上周三晚上”/“昨晚”/“画得还挺像”），可能答出任一版本；完全重复条目在普通回忆路径可能触发 `ambiguous`。README §9 已承认污染并建议新建 scope，但同节又说本机 `POST /v1/scopes` 返回 422（该建议不可执行），只剩“每次换唯一素材”这一条可行缓解。 |
| 4 | 断言是否被改弱 | **FAIL（弱断言；结果经独立证据仍为真）** | `acceptance.py`：① B 位置只查 `"阁楼" in ab and "暗格" in ab`，不查“西墙/暗格里”，README 却声称“逐字一致”——答错西墙、语序错乱仍会 PASS；② C 只查 `"乌龟" in cc`，而库里有 7 条互相矛盾的乌龟记忆，选错版本/答错时间仍 PASS；③ E 只查桂花酒/槐树/月亮落进米缸，**无法区分**新写的 c7db 记忆与库中另外 5 条同文桂花酒记忆（本次靠 node outputs 才确认选中的是 c7db）；④ 未断言 B/C/D/E_B 不写记忆（本次靠只读查库确认未污染）；⑤ D 不检查是否复述“翡翠扳指”（`verify-cross-session.sh` 有，`acceptance.py` 无）；⑥ 无 `ambiguous` 分支用例；⑦ 串味关键词是静态小名单（桂花酒/陈年老酒/檀木匣子/乌木算盘/来年春暖/半城烟雨），漏掉紫铜香炉、铜钥匙、酱缸等现存记忆。 |
| 5 | 错误分支覆盖 | **PASS_WITH_ISSUES** | 已覆盖（由 DB `workflow_node_executions.outputs` 实证）：`telling` 短路（A/E_A，`mode=telling,has_evidence=false`）、`tuofu_latest`（B/E_B，B 选中 b8a4 罗盘、E_B 选中 c7db 桂花酒）、`matched`（C）、`none` 拒答（D）、`n_gate` true（A/E_A）与 false（B/C/D/E_B）、模型台词不可用时确定性重写（B：LLM raw=“这事我账本上没记…”，最终输出由 n_code 重写）、证据复读兜底（C）。**未覆盖**：`ambiguous`（多候选同分）、`tuofu_object` 正例（指定物品且命中）、提问型条目过滤的直接断言、>100 条溢出、pc_search/pc_memory_list 超时或失败、空 query、pc_remember 写入失败。 |
| 6 | 是否存在伪造通过（写死答案/按问句特判） | **PASS** | 通读两个代码节点全文（`n_pick` 6,478 字符 / `n_code` 3,645 字符，取自线上 draft）：无“桂花酒/黄铜罗盘/乌龟/翡翠扳指/北风卷地/月亮落进米缸/北斗七星/老槐树/陈年老酒/檀木匣子/乌木算盘”等测试常量（对 `dsl/npc-tavern.yml` 全文 grep 亦 0 命中）；无 `if query == …` 之类按测试问句特判；逻辑为通用正则抽取 + 二元组重合 + 记录时间排序 + 写入门控。运行时也可见通用性：A/E_A 走 telling、B/E_B 走 tuofu_latest、C 走 matched、D 走 none，均由输入内容决定而非问句白名单。 |
| 7 | 密钥泄露 | **PASS** | 对 `dify/` 全目录做 `sk-… / app-… / Bearer … / eyJ… / 64 位 hex / password=` 扫描：命中项全部是 **插件内容哈希**（`knqiufan/powercontext:0.0.1@4dbd70e…`、`langgenius/ollama:1.0.3@1086758…`）、draft `hash`、tenant UUID、`scope_id`（`scp_…`，无 Token 时不可用），不含任何 API Key / Bearer Token / 管理员密码。DSL 三个工具节点均为 `is_team_authorization: true`、`tool_configurations: {}`；`.env.example` 的 `DIFY_AGENT_LOCAL_SANDBOX_AUTH_TOKEN`、`POWERCONTEXT_SERVER_AUTH_TOKEN`、`OPENAI_COMPATIBLE_API_KEY`、`DIFY_APP_KEY` 均为空；README 只出现 `$TOKEN`/`app-xxxxxxxx` 占位符。**次要运维项**：VM `/tmp/appkey_c228.txt`（本次验收创建的应用 Key）权限为 `-rw-rw-r--`，不在交付物内，但建议验收后删除/轮换。 |
| 8 | 文档与部署一致性 | **PASS_WITH_ISSUES** | 抽查 10+ 处：9 节点/9 边 ✓、`pc_search limit=8` ✓、`pc_memory_list limit=100` ✓、`qwen2.5:3b / temp 0.4 / max_tokens 200` ✓、LLM 提示词规则（无证据只答“账本上没记”/多候选反问）✓、`pc_remember kind=agent-note` ✓、`n_gate: n_code.should_remember is true` ✓、`answer={{#n_code.reply#}}` ✓、记忆格式 `【托付】物品=…｜位置=…｜标记=…｜暗号=…｜来源会话=…｜记录时间=…｜原话=…` ✓、Dify 镜像 `langgenius/dify-api:1.17.1` ✓、15 个 Dify 容器 running ✓、20 个插件工具（regression.txt）✓。**不一致**见“重要/次要问题”I2、I5、M1、M2。 |
| 9 | 竞赛要求冲突（未做事却声称/证据不符） | **PASS_WITH_ISSUES** | 正面：README §9 明确声明未使用 `vector`/`hybrid`（实测 500），未声称语义检索；实际用 `pc_search`（text/BM25）+ `pc_memory_list`，与代码一致；m3_real_acceptance 的答案/耗时/conversation_id 与 DB 完全吻合，未发现“运行证据与实际不符”。**过度声称**：① §0 表格声称最终 9 节点 DSL 做过“导出→全新导入→发布→运行”回归（§5.4 本身只是“应满足”清单，不是完成声明），但唯一的往返导入证据 `m3_m4_cross_session.txt` 是 **旧应用 `84eca85c…` + 8 节点 DSL**，最终 9 节点 DSL 无全新导入证据；② §6 声称“模型再怎么胡说，最终输出的事实只能来自账本”，实际 `n_code` 只检查四个字段是否**部分词面出现**，模型若四项都点到再附加编造细节，会原样保留；③ “官方 PowerContext 插件”中的“官方”无法离线核验（插件标识为 `knqiufan/powercontext`）；④ 11:56:50 新增的 `FINAL_CLOSURE_REPORT.md` 把“独立审核”标为 **PASS**、把“文档与部署一致”标为 **PASS**，与本报告的 PASS_WITH_ISSUES + 1 项 FAIL 相矛盾（详见 I5）。 |
| 10 | 备份可恢复性 | **PASS_WITH_ISSUES** | 最新备份 `npc-before-grounded-fix-20261031T032600Z.json`（36,542 B，11:26）：含 `app_id/draft/draft_graph/published_graph`；draft 与 published 均 **8 节点/8 边**，id 含 `start/answer` 与 `n_gate/n_remember`，边对完整一致（该备份对应整改前 8 节点版本，节点数与其版本相符）。较早备份 `npc-before-grounding-hotfix-…024548Z.json`（32,022 B）：8 节点/7 边，含 `draft_id/published_id`。**缺口**：没有最终 9 节点版本的备份；恢复动作未演练（会写系统，未做）。 |

**计数：PASS 4 项（1/2/6/7）；PASS_WITH_ISSUES 5 项（3/5/8/9/10）；FAIL 1 项（4）。阻断 0 项。**

---

## 二、关键证据明细

### 2.1 图一致性（检查项 1）

- 已发布导出：`data` 长度 26,244 字符，SHA256 `16dddf207973f285cae9939e66a4846e067fd3f87bad9a94e4c9cf8ed3290198`。
- 本地 `dify/dsl/npc-tavern.yml`：28,449 B，SHA256 同上（YAML 序列化风格不同，内容字节级等价于导出 `data`）。
- 草稿 vs 发布：`n_pick`/`n_code` 的 `code` 哈希分别 `d041ac2fe51fa937…` / `b883a39c1fa05cc2…`，draft 与 published 完全相同；9 节点 `data` 逐字段 JSON 比对 0 差异；9 条边 id/源/柄/目标 0 差异。
- 关键参数：`n_search`（`pc_search`，limit=8，query=`sys.query`）、`n_ctx`（`pc_memory_list`，limit=100，include_inactive=false）、`n_remember`（`pc_remember`，kind=agent-note，text=`n_code.memory`）。

### 2.2 验收真实性（检查项 2）

DB 只读查询（`dify-db_postgres-1`）`messages` / `workflow_runs` / `workflow_node_executions`：

| 用例 | conversation_id | message_id | UTC 时间 | 实际节点链 | n_pick mode | gate |
| --- | --- | --- | --- | --- | --- | --- |
| A | `b8a4de45-06b7-4e75-ba77-bc9c977da0b1` | `a5eddc18-…` | 03:45:14 | 9 节点（含 n_remember） | telling | true |
| B | `ec460f85-cac0-4340-b4c6-ebe2c7c9d71f` | `e9dddc85-…` | 03:45:48 | 9 节点 | tuofu_latest | false |
| C | `849c0c9b-9349-4cb4-9afc-8823254f2cde` | `8379393a-…` | 03:46:27 | 9 节点 | matched | false |
| D | `914dcc4f-d7cf-48f7-8880-9a23634df793` | `d9ad76cf-…` | 03:46:35 | 8 节点（无 n_remember） | none | false |
| E_A | `c7db2dd7-26cb-4ff6-9a56-26f05b2de5fe` | `f3816392-…` | 03:46:55 | 9 节点（含 n_remember） | telling | true |
| E_B | `cacad589-388f-4d6c-a052-36066ae32b71` | `b0f9aa0e-…` | 03:47:23 | 9 节点 | tuofu_latest | false |

- 6 条消息的 answer 与 `acceptance_result.json` 逐字一致；`msg_id` 全部一致。
- 6 条 `workflow_run_id` 均指向 `baf42da0-…`（发布版本），非旧版本；A 的 `n_code.memory` 为 `【托付】…来源会话=b8a4…｜记录时间=20261031T034546…`，与 PowerContext 条目、与 JSON 的 `A_mem` 三方一致。
- PowerContext 中按 `来源会话=` 统计：8 条、8 个不同会话；A、E_A 在其中；B/C/D/E_B 不在其中（未写记忆）。

### 2.3 记忆库与污染（检查项 3）

- 总数 49（`limit=100` 一次取完，`next_cursor=null`）；`【托付】` 8 条；含 `来源会话=` 8 条。
- 提问型：以 `？/?/吗` 结尾 13 条；含问号/“吗” 14 条（README 的“14 条”按后者成立，regression.txt 的 13 按前者成立）。
- 重复：5 组、额外 8 份；例：“你门口那盏灯笼还亮着吗？”×4、“我坦白——你门口那盏灯笼上的乌龟，是我上周三晚上画的”×3、“你后厨那口酱缸还在用吗？”×2。
- 主题分布：桂花酒 6、乌龟 7、酱缸 4、黄铜罗盘 1、“测试账本” 1。
- 4 条 `【托付】` 无 `记录时间=`（旧版本遗留），在 `n_pick` 排序中按 `"0"` 处理，仅作兜底。

### 2.4 分支执行证据（检查项 5）

- `n_pick` 输出（DB `workflow_node_executions.outputs`）：
  - A/E_A：`{"mode":"telling","has_evidence":false,"ambiguous":false}`
  - B：`{"mode":"tuofu_latest","evidence":"【托付】物品=一只黄铜罗盘…来源会话=b8a4…记录时间=20261031T034546…"}`
  - C：`{"mode":"matched","evidence":"老陈，跟你说个事——我在你门口那盏灯笼上画了只乌龟，画得还挺像"}`
  - D：`{"mode":"none","has_evidence":false}`
  - E_B：`{"mode":"tuofu_latest","evidence":"【托付】物品=一坛桂花酒…来源会话=c7db…记录时间=20261031T034722…"}`
- `n_code`：B 的 `raw`（LLM 原话）为“这事我账本上没记，你别蒙我。”，`reply` 为四要素确定性重写；C 的 `raw` 为“没有相关记录。”，`reply` 为证据复读兜底；A/E_A `should_remember=true`，其余 `false`。

### 2.5 密钥扫描（检查项 7）

- 扫描模式：`sk-[A-Za-z0-9_-]{16,}`、`app-[A-Za-z0-9]{20,}`、`Bearer [A-Za-z0-9._-]{20,}`、`eyJ…`、`\b[0-9a-f]{64}\b`、`password|passwd|pwd = …`。
- 命中：仅插件内容哈希（DSL 5 处、DEPENDENCIES 2 处、audit/online_published.yml 4 处）、FINAL_AUDIT 的 draft hash、tenant UUID、scope id。**未发现**任何 API Key、Bearer Token、JWT、管理员密码。
- VM `/tmp/appkey_c228.txt` 存在（权限 664），为验收临时应用 Key，不在 `dify/` 交付物内；建议清理/轮换。

### 2.6 备份结构（检查项 10）

```
npc-before-grounded-fix-20261031T032600Z.json (36,542 B, 11:26)
  keys: app_id, draft, draft_graph, published_graph
  draft_graph:      8 nodes / 8 edges  ids 含 start,answer,n_gate,n_remember
  published_graph:  8 nodes / 8 edges  同上
npc-before-grounding-hotfix-20261031T024548Z.json (32,022 B, 10:46)
  keys: app_id, draft_graph, draft_id, published_graph, published_id
  draft_graph:      8 nodes / 7 edges
  published_graph:  8 nodes / 7 edges
```
两份均含 `draft_graph` 与 `published_graph`、均含 start/answer；节点数与各自对应版本一致。**但没有最终 9 节点版本的备份**。

---

## 三、发现的问题

### 阻断
（无）

### 重要

**I1. 验收断言弱于文档声明，部分错误无法被自动发现**
- 复现：阅读 `D:\OceanBase-2026\.pcfix\acceptance.py` 第 118–131 行；`B 报出位置` 仅 `"阁楼" in ab and "暗格" in ab`；`C 回答` 仅 `"乌龟" in cc`；`E` 仅三项关键词；未检查 B/C/D/E_B 是否写记忆。
- 影响：答错西墙、把“上周三晚上”答成“昨晚”、把 E 的答案取自旧桂花酒记忆，均可 PASS；README §5.3 的“逐字一致”与 acceptance.py 的“命中正主记忆”被高估。
- 建议：位置改为整串 `你阁楼西墙的暗格里`；C 断言具体版本（记录时间/来源会话）；E 增加对 `n_pick.evidence`/`来源会话=c7db` 的核对（或改用唯一素材）；增加“提问轮不得新增记忆”的断言（按 conv_id 查库）；扩充串味名单或改为“回答中的物品名必须属于选中证据”。

**I2. 最终 9 节点 DSL 的“全新导入→发布→运行”无证据**
- 复现：`dify/evidence/m3_m4_cross_session.txt` 第 4、5、9 行显示该往返测试的应用是 `84eca85c-30b5-4416-9e99-a6eca7a5ba4f`、8 节点；最终应用 `c228d7fa-…` 的 9 节点 DSL 没有对应导入记录；`regression_before_fix.txt` 只覆盖整改前。
- 影响：README §0 表格的“已做”属于未证实的声称（§5.4 本身是“应满足”清单，不是完成声明）；若评审要求重新导入 DSL，存在未知风险。
- 建议：在一个临时空白应用做一次 9 节点 DSL 的导入→发布→跑 A/B/D，留存 `status=completed` 与运行输出；或在 README 改为“已在旧版 8 节点上验证往返导入，最终 9 节点版经 API 构建并发布”。

**I3. `n_code` 的“覆盖度校验”是部分词面匹配，无法阻止附加编造**
- 复现：`n_code` 中 `_covered(reply, value)` 只要求 `_grams(reply) & _grams(value)` 非空；`missing` 为空即保留模型原话。如 reply 只提到“阁楼”，对 `你阁楼西墙的暗格里` 也算 covered；四项都点到后再加一句编造细节，会原样输出。
- 影响：README §6 的“模型再怎么胡说，最终输出的事实只能来自账本”不成立；当前测试未触发（B/E 的 LLM 原话被整体否定后重写），但演示时可能输出“正确四要素 + 错误附加信息”。
- 建议：改为整串包含或高阈值覆盖（如位置必须整串出现、每项覆盖率 ≥0.8），并对 reply 中不在证据里的“物品/地点/数字”做否定扫描；或统一使用 `_compose(attrs)` 作为唯一输出，LLM 仅提供语气模板。

**I4. 共享 scope 测试数据污染，独立回忆场景会答成“最新一条”**
- 复现：`POST /v1/memory/entries/list` 返回 49 条；其中 `【托付】` 8 条。按 `n_pick` 的 `tuofu_latest` 逻辑（`记录时间` 降序）**推算**：不先写新事实、直接问“你还记得我之前托你保管的那件东西吗？”，会选中最新 = `c7db…｜20261031T034722｜桂花酒`（不是罗盘）。灯笼/乌龟有 7 条矛盾版本。
- 影响：演示若直接问旧事，答案可能与讲解脚本不一致；完全重复条目还可能触发 `ambiguous` 反问。README §9 的“新建 scope”建议在本机不可执行（同节承认 `POST /v1/scopes` 422）。
- 建议：演示脚本固定先写一条唯一素材再泛问；或在演示前用受控方式清理/新建 scope（需系统负责人批准）；README 把“新建 scope”改为可执行的替代方案。

**I5. `FINAL_CLOSURE_REPORT.md`（11:56:50 新增）把独立审核标为 PASS，与 `INDEPENDENT_AUDIT.md` 的 PASS_WITH_ISSUES + 1 项 FAIL 矛盾**
- 复现：`FINAL_CLOSURE_REPORT.md` L198 `| 独立审核 | PASS |`、L199 `| 文档与部署一致 | PASS |`、L201 `| Git 可交付 | PASS | 本地提交，工作区 clean |`；而本报告结论为 PASS_WITH_ISSUES、检查项 4 为 FAIL、检查项 8 为 PASS_WITH_ISSUES。L220 时间线还写着“12:00+ … 独立审核、Git 提交”，在 11:57 的审核时点属于未来时间。
- 影响：最终报告是评审直接阅读的交付物，却把独立复核结果写成全 PASS；评审若对照两份文件，会认为审核结论被改写。其中“文档与部署一致”一行的证据只覆盖 DSL 字节一致（md5 正确），并未覆盖 README 的 I2/M1/M2，不能据此判该检查项 PASS。“工作区 clean”在 11:56–11:57 仍有文件写入（README 28,400 B、本报告、闭包报告）的情况下存疑，且本审核按任务要求未做 git 操作，无法验证。
- 建议：把“独立审核”行改为 `PASS_WITH_ISSUES（无阻断，1 项 FAIL：断言强度；见 INDEPENDENT_AUDIT.md）`；把“文档与部署一致”改为 `PASS_WITH_ISSUES（I2/M1/M2）`；删除“工作区 clean”或补 commit hash/时间并重跑 `git status`；修正 12:00+ 的未来时间线。

### 次要

**M1. README 节点接线描述过期**：§4.7 第 3 条写“确认「校对台词」节点接收 `n_search.json`”；实际 `n_code.variables` 为 `n_llm.text / sys.query / n_pick.ledger / n_pick.evidence / n_pick.attrs / n_pick.mode / n_pick.has_evidence / n_pick.ambiguous / sys.conversation_id`，不含 `n_search.json`。建议改正。

**M2. README 若干数字/行为描述与实现不符**：
- §6 “三项以上都覆盖 → 保留模型台词”：实际是“所有已解析字段都被覆盖（missing 为空）才保留”，没有 3/4 阈值；
- §6 “以 ？/吗/呢 结尾”：代码只判 `？/?/吗` 与 `还记得`，不含“呢”；
- §6 “讲述短路…不检索”：`n_search`/`n_ctx` 仍会执行，只是 `n_pick` 不采用（DB 节点执行可见）；
- §6 “n_code 从证据抽取四要素”：抽取实际在 `n_pick.attrs`，`n_code` 消费 attrs，并为写记忆从 query 再抽取；
- §2 “Dify 的 12 个容器”：实际 15 个 Dify 容器；
- §9 “当前账本 48 条”：快照为 49；§10 目录树未列出实际存在的 `regression_before_fix.txt`（整改前回归，含 `REPEAT_EXIT=0`）。

**M3. 备份未覆盖最终版本**：最新备份为整改前 8 节点/8 边；最终 9 节点图仅存在于 Dify 与本地 DSL。恢复动作未演练。建议补一份 9/9 备份并在一台临时环境演练恢复。

**M4. VM `/tmp/appkey_c228.txt` 权限过宽**：`-rw-rw-r--`，其他本地用户可读；该 Key 可调用应用 API（会产生新记忆）。建议验收后删除并轮换，或改为 `chmod 600` + 用后即删。

**M5. 审核期间交付物发生替换（移动靶）**：11:48:32 时 `dsl/npc-tavern.yml` 为 16,317 B/旧 8 节点，随后被替换为 28,449 B/最终 9 节点（mtime 11:48:11）；README 在审核期间三次更新（27,857→28,400→28,404 B），`FINAL_CLOSURE_REPORT.md` 于 11:56:50 新增。本报告以 **11:58** 快照哈希为准（见下），引用到的 README 条目在 11:59 复测仍成立。建议交付冻结后再做一次最终哈希核对。

**M6. `evidence/audit/` 是整改前 8 节点快照**：`online_published.yml` 15,389 B、`online_draft.json` 13,974 B，均非当前图；README 已标注“整改前”，但评审若只看该目录会误判。建议在文件名/首行加“PRE-FIX”标记或补一份当前图快照。

---

## 四、未覆盖风险

1. **最终 9 节点 DSL 的干净导入/发布/运行**未实测（需新建应用，属写操作）；仅验证了 YAML 可解析、结构与线上一致。
2. **备份恢复**未演练（需写 draft/published）；“可恢复”只做了结构校验。
3. **对抗性新会话**未测（按任务要求不发起新聊天）：`ambiguous` 多候选、近似重复、空 query、超长 query、指定物品正例均未覆盖；这些场景可能暴露 I3/I4。
4. **>100 条分页**未测：当前 49 条；超过 100 后 `pc_memory_list` 只取 100 条，最老记忆会丢出候选池。
5. **插件“官方”属性**未核验：`knqiufan/powercontext:0.0.1` 的来源/签名/官方背书无法离线确认。
6. **多用户/多 scope 隔离**未测：当前所有测试共用一个 scope。
7. **模型不确定性**：qwen2.5:3b 每个用例只跑一次；换模型/换温度后的行为未验证。
8. **工具失败路径**：pc_search/pc_memory_list 超时、返回 4xx/5xx 时的工作流行为未测。
9. **审核快照的时效性**：交付物在审核期间仍在被其他执行体更新（README 于 11:56 二次更新，`FINAL_CLOSURE_REPORT.md` 于 11:56:50 新增）；本报告只对闭包报告做了要点比对，未逐条复核其全部 222 行，最终以本报告记录的哈希为准。
10. **未验证 Dify 控制台之外的管理面**（插件凭据表内容、DB 加密、审计日志），仅确认交付物与 DSL 无明文凭据。

---

## 五、审核快照哈希（可复核）

| 文件 | 字节 | SHA256（前 16 位） |
| --- | ---: | --- |
| `dify/dsl/npc-tavern.yml` | 28,449 | `16DDDF207973F285`（= 线上导出 `data` 全哈希 `16dddf207973f285cae9939e66a4846e067fd3f87bad9a94e4c9cf8ed3290198`） |
| `dify/README.md` | 28,404 | `76D7D8B382FA6C7A`（11:58 快照；11:57 为 28,400 B/9DA71467，引用条目未变） |
| `dify/evidence/FINAL_CLOSURE_REPORT.md` | 11,048 | `0CAF1CCE62EDE8BB` |
| `dify/evidence/acceptance_result.json` | 2,244 | `3E6C9611EC2A5DB1`（与 VM 同名文件同哈希） |
| `dify/evidence/m3_real_acceptance.txt` | 5,850 | `A62E1FC963DEB101` |
| `dify/evidence/regression.txt` | 3,433 | `47263DDC5758F1BC` |
| `dify/evidence/FINAL_AUDIT.md` | 13,074 | `E4600D203468146E` |
| `dify/examples/verify-cross-session.sh` | 6,116 | `70539816CCFFF5A7` |

Dify 侧：草稿 `updated_at=1793418310`（2026-10-31 11:45:10 +08），9 节点/9 边；发布版本 `baf42da0-8c8d-4792-96f0-9cffe6391925`（03:45:10 UTC）。PowerContext 侧：scope `scp_11jkzk20vg44thgpwz16hywjrc`，49 条，`next_cursor=null`。

---

## 六、最终判定

- **核心结论**：线上 9 节点图、本地 DSL、验收结果三者真实且可复现；跨会话召回（A→B、E_A→E_B）由 `workflow_node_executions` + PowerContext `来源会话` 双向证实；两个代码节点无测试常量特判；交付物无密钥泄露。
- **不通过项**：检查项 4（断言强度）为 FAIL，但属“测试不够严”，不是“结果造假”；实测结果已由独立 DB/记忆库证据补强。
- **总评**：**PASS_WITH_ISSUES**。建议在提交前处理 I1–I5（尤其 I1/I2/I5），并补 9 节点备份与最终 DSL 的全新导入证据。