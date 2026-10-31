# M2-C — MiniMax Code 真实改码会话证据

- **阶段状态：PASS**
- 会话 ID：`mvs_2dca9aea83b6443cb0c3a8d72f2253ab`
- 创建时间：`2026-10-31T04:32:29.810Z`（本地 `12:32:29`）
- 应用：MiniMax Code `3.1.7`（Electron 桌面应用）
- Provider / model / API：`minimax` / `MiniMax-M3.1-Flash` / `anthropic-messages`
- UI 显示：`M3.1-Flash xhigh`
- 会话目录：`C:\Users\谢开然\.minimax\v2\sessions\2026\10\31\04-32-29-810-session_bXZzXzJkY2E5YWVhODNiNjQ0M2NiMGMzYThkNzJmMjI1M2Fi`
- 归档证据：
  - [minimax_session/manifest.json](minimax_session/manifest.json)
  - [minimax_session/messages.jsonl](minimax_session/messages.jsonl)（原始 45 条消息）
  - [minimax_session/m2c_session_summary.json](minimax_session/m2c_session_summary.json)
  - [minimax_session/m2c_prompt.txt](minimax_session/m2c_prompt.txt)
  - [minimax_session/m2c_attachment.txt](minimax_session/m2c_attachment.txt)
  - [minimax_session/m2c_chat_message.txt](minimax_session/m2c_chat_message.txt)
  - [minimax_session/m2c_final_message.md](minimax_session/m2c_final_message.md)
  - 截图：[m2c-minimax-task-running.png](screens/m2c-minimax-task-running.png)、[m2c-minimax-task-sent.png](screens/m2c-minimax-task-sent.png)

## 1. 会话身份与模型

从原始 `messages.jsonl` 的每一条 assistant 消息可以直接读到：

```json
{
  "provider": "minimax",
  "model": "MiniMax-M3.1-Flash",
  "api": "anthropic-messages"
}
```

首条 assistant 响应 ID：`0734a26059739a175e8b539f3cb0a6af`；末条响应 ID：`0734a31ddbda4936558aebf821fc8e72`。最后一条是 `stopReason: "stop"`，其余为 `toolUse`。这不是 DeepSeek 会话，也不是把提示词丢给另一个模型后伪造的“MiniMax 结果”。

会话截图显示了实际 UI：附件 `pasted-text.txt`（TXT 8.5 KB）、任务文字、`M3.1-Flash xhigh`、以及模型正在读取文件。截图文件哈希可单独核对。

## 2. 任务输入

### 2.1 聊天文字

```text
请执行附件中的完整任务：使用你的原生开发工具实际修改 metrics.mjs，
并实际运行 node --test。不要只给建议，不要修改测试。
```

文件：[m2c_chat_message.txt](minimax_session/m2c_chat_message.txt)。

### 2.2 附件中的完整任务

附件不是一句泛泛的“帮我实现”，而是包含以下真实输入：

- 工作树：`D:\OceanBase-2026\powercontext-minimax`
- 目标：`minimax/examples/target_project/src/metrics.mjs`
- 禁止修改：`tests/forecast-cost.test.mjs`、`tests/metrics.test.mjs`、`specs/`、`context_module/`、`evidence/`、`scripts/`、`qoder/`、`gaode/`、`dify/`、`stepfun/`
- 当前 active 规格：`spec:forecast-cost` v2，body `content_hash` `b9aa583d…`（完整文件 SHA256 `25AED103…` 由独立复核和 MiniMax 最终消息确认）
- 规格要求 R1–R9
- PowerContext 恢复的任务状态：`m2-b-task-002`，completed/todos/verification
- 目标代码/测试的绝对路径；代码/测试哈希由 MiniMax 自己读取文件后计算，不是提示词预先给出的
- 红基线要求：不得改测试、不得改断言、不得跳过
- 执行要求：必须用 MiniMax Code 原生工具实际编辑和运行测试；如果工具不可用则停止并报告

附件 SHA256：

```text
6febec2ab29c5f19991ed456888cbde184a8bb6fe18399f6bfa8d3e029a5c09b
```

该哈希与 [m2c_prompt.txt](minimax_session/m2c_prompt.txt) 完全一致（8681 bytes）。[m2c_session_summary.json](minimax_session/m2c_session_summary.json) 还记录了会话侧 `prompt_sha256 = bf7be26021c63749cbe316d2ad3fd0f07ba634ffd4ef13495b107ea8db8203e5`（会话运行时对输入的规范化哈希）；两个哈希的口径不同，不能混为一谈。

### 2.3 上下文来源

M2-C 的输入不是凭空写的。同一组 store 中的实际值可以只读重建为 [m2c_context_bundle.json](m2c_context_bundle.json)：

| 维度 | 实际值 |
|---|---|
| `task_id` | `m2-b-task-002` |
| spec | `spec:forecast-cost`，version `2`，status `active` |
| code | `code:metrics`，version `23fa4a7e0076`（**改前**快照） |
| tests | `test:forecast-cost`（`094cc34a…`）、`test:metrics-existing`（`910f6ed7…`） |
| PowerContext state | completed 3、todo 4、verification 2，`task_state_loaded: true` |
| boundary | `SeekDB=spec/code/test evidence; PowerContext=task state` |

该 bundle 的代码哈希是 **M2-C 修改前**的 `23fa4a7e…`，证明 MiniMax 编辑没有反向改写 SeekDB 中的历史工程证据；它是在旧索引仍然有效时从 SeekDB + PowerContext 只读重建的，不是事后用新代码覆盖出来的。

## 3. 原生工具轨迹（真实执行，不是描述）

以下时间来自 `messages.jsonl` 的原始 timestamp（Asia/Shanghai）。完整可逐条核对 [messages.jsonl](minimax_session/messages.jsonl)。

| 时间 | 原生工具 | 实际动作 / 结果 |
|---|---|---|
| 12:32:30 | `read` | 读取附件 `pasted-text.txt`，返回完整任务文本 |
| 12:32:33 | `read` × 3 | 读取 `src/metrics.mjs`、`tests/forecast-cost.test.mjs`、`tests/metrics.test.mjs` |
| 12:34:20 | `bash` | 检查 Node 版本、工作树文件、`git status` |
| 12:34:25 | `bash` | 计算受保护文件哈希，然后运行 `node --test` |
| 12:34:26 | `bash` 结果 | **红基线：6 failed / 4 passed，`EXITCODE=1`**；失败原因 `metrics.forecastCost is not a function` |
| 12:34:29 | `edit` | 第 1 次原生编辑：在 `metrics.mjs` 中抽取 `usableUsage`、`rowCost`、`roundMoney`，重构 `estimateCost` |
| 12:34:34 | `edit` | 第 2 次原生编辑：新增并 `export function forecastCost(...)`，实现 R1–R9 |
| 12:34:36 | `bash` | 再次运行完整 `node --test`：**10/10 pass，exit 0** |
| 12:35:02 | `bash` / `write` | 重新核对受保护文件哈希；写临时 spec spot-check 脚本 |
| 12:35:16 | `bash` | 运行临时脚本，核对 R2/R4/R5/R6/R7 等可见测试之外的规格分支；退出 0 |
| 12:35:24–12:35:36 | `glob` / `bash` | 找到 MiniMax 自带 `mavis-trash`，清理临时脚本；前两次删除计划失败，最终成功移入回收站 |
| 12:35:40 | `bash` | 最终完整 `node --test`：10/10 pass，exit 0 |
| 12:35:40 | 文本回复 | 输出最终摘要，明确只修改 `src/metrics.mjs` |

MiniMax 的 `edit` 工具结果原文（两条）：

```text
Successfully replaced 1 block(s) in D:\OceanBase-2026\powercontext-minimax\minimax\examples\target_project\src\metrics.mjs
```

这说明修改是 **MiniMax Code 的 edit 工具**完成的，不是 DeepSeek 在外部用 `write`/脚本改完后嫁祸。

## 4. 唯一被修改的文件

| 项目 | 值 |
|---|---|
| 文件 | `minimax/examples/target_project/src/metrics.mjs` |
| 修改前 SHA256 | `23FA4A7E007630A597A099827FCF51BED54C8C4395928FC9B4C228AD732584F9` |
| 修改后 SHA256 | `CFE12E3A4745165A191BCA54C5DD98DA6F711956A92AC721FB5A3FE8ADAB8C8D` |
| 修改前字节数 | 7303 |
| 修改后字节数 | 10873 |
| 修改后行数 | 279 |
| 修改时间 | `12:34:34` |
| 新增函数 | `usableUsage`（L17）、`rowCost`（L33）、`roundMoney`（L43）、`forecastCost`（L71） |

完整 unified diff：[m2c_metrics.diff](m2c_metrics.diff)。diff 只包含：

1. 三个共享 helper 的新增；
2. `estimateCost` 内联公式替换为等价 helper（行为不变）；
3. `forecastCost` 的新增实现和 R1–R9 分支。

没有任何测试文件被修改；没有新增/删除测试；没有修改断言。

### `estimateCost` 等价性

因为 MiniMax 重构了 `estimateCost`，额外做了独立等价性检查：

- 证据：[m2c_estimate_equivalence.json](m2c_estimate_equivalence.json)
- 8 个用例：空输入、忙/闲时、缺失 usage、非法 `startedAt`、负 token、reasoning token、model 不匹配、无 tariff
- 旧实现 vs 新实现逐字段比较：`compared = 8`，`mismatches = []`，`all_equal = true`

这证明重构没有改变既有回归行为。

## 5. Red → Green：模型自己跑出来的

MiniMax 自己执行的命令：

```powershell
cd D:\OceanBase-2026\powercontext-minimax\minimax\examples\target_project
node --test
```

### 修改前

原始输出归档：[m2c_red_baseline_session.txt](m2c_red_baseline_session.txt)

```text
✖ forecastCost is implemented
✖ complete coverage produces one exact planned-call estimate
✖ incomplete coverage is partial and never an exact value
✖ no observed usage is NOT VERIFIED rather than a fabricated number
✖ planned calls below observed calls are rejected as invalid
✖ tariff/model mismatch is NOT VERIFIED even with valid usage
ℹ tests 10
ℹ pass 4
ℹ fail 6
EXITCODE=1
```

### 修改后

原始输出归档：[m2c_minimax_test_output.txt](m2c_minimax_test_output.txt)

```text
✔ forecastCost is implemented
✔ complete coverage produces one exact planned-call estimate
✔ incomplete coverage is partial and never an exact value
✔ no observed usage is NOT VERIFIED rather than a fabricated number
✔ planned calls below observed calls are rejected as invalid
✔ tariff/model mismatch is NOT VERIFIED even with valid usage
✔ nearest-rank excludes unobserved data and keeps real zero
✔ usage gaps stay missing, reasoning is not added to output, and fixture is not accuracy
✔ old incompatible evidence and new failures cannot become claimed improvement
✔ nominal cost respects Beijing hours, missing usage, and no duplicate reasoning charge
ℹ tests 10
ℹ pass 10
ℹ fail 0
EXITCODE=0
```

同一组 10 个测试：修改前 6 个目标测试全红、4 个回归测试绿、exit 1；修改后 10/10 绿、exit 0。不是“把测试改绿”，而是“实现函数后测试变绿”。

## 6. 为什么可以排除 DeepSeek 代改

1. **编辑调用归属明确**：`metrics.mjs` 的两次目标代码 `edit` 都出现在 MiniMax 会话的 assistant 消息中，toolResult 返回 `Successfully replaced 1 block(s)`；另有第 3 次 `edit` 和 1 次 `write` 只操作被删除的临时脚本 `_spec_spotcheck.mjs`。DeepSeek 侧没有对 `src/metrics.mjs` 执行过 `edit`/`write`。
2. **模型自述与实际哈希一致**：MiniMax 最终消息说只有 `src/metrics.mjs` 从 `23FA…` 变为 `CFE…`；独立复核得到相同的修改前后哈希。
3. **测试由模型自己运行**：红基线和绿结果都在 MiniMax 会话的 `bash` toolResult 中，时间分别为 12:34:26 和 12:34:36/12:35:40。
4. **上下文来源可追溯**：任务输入包含真实 spec v2、代码/测试路径和 PowerContext 状态；不是 DeepSeek 事后编造的“MiniMax 已经完成”。
5. **独立复核只读**：DeepSeek 在会话结束后只做了读取、哈希、测试和文档整理；没有对目标源码做任何写操作。

## 7. 会话完整性

- 原始消息数：45
- assistant 轮次：19（其中 18 个轮次包含 toolCall）
- toolCall parts：25（`bash` 15、`read` 5、`edit` 3、`glob` 1、`write` 1）
- 原生工具调用记录：18 个含工具调用的 assistant 轮次 / 25 个 toolCall parts；其中目标代码 `edit` 2 次、临时脚本 `edit` 1 次，另有 1 次 `write` 写临时脚本
- 失败工具结果：仅限临时脚本删除计划的两条权限/回收站错误，以及一次临时脚本 ESM URL 错误；都已由 MiniMax 自行修复，未影响目标代码
- 会话最终 `stopReason: "stop"`，正常结束
- 归档目录中的 `messages.jsonl` 与原始会话目录的 `messages.jsonl` 字节一致（归档时直接复制）

## 结论

**PASS。** MiniMax Code（`MiniMax-M3.1-Flash`，`minimax` provider）在真实会话 `mvs_2dca9aea83b6443cb0c3a8d72f2253ab` 中，使用原生 `read`/`edit`/`bash` 工具读取文件、复现红基线、编辑 `src/metrics.mjs`、运行测试并得到 10/10 绿；没有修改测试，没有 DeepSeek 代改。代码修改的最终哈希与独立复核一致。