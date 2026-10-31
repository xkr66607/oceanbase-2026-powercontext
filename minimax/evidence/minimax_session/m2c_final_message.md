任务已完成，`node --test` 10/10 全绿（exit code 0）。

## 实际修改的文件

只有一个：`D:\OceanBase-2026\powercontext-minimax\minimax\examples\target_project\src\metrics.mjs`（SHA256 从 `23FA4A7E…` → `CFE12E3A…`）。

## forecastCost 关键实现要点

**抽取共享计价规则**（避免 `estimateCost` 与 `forecastCost` 漂移，行为保持不变）：
- `usableUsage(p)` — R1：仅当 `startedAt` 可解析且 `input_tokens`/`output_tokens` 为非负 safe integer 时返回 usage，缺失/畸形 usage 一律不当作0。
- `rowCost(usage, tariff)` — R3：与 `estimateCost` 完全相同的北京忙闲时段规则（`getUTCHours()` +8 小时偏移，`[8,22)` 为忙时），只按 `output_tokens` 计费，**不单独计费 `reasoning_tokens`**。
- `roundMoney(v)` — R3：金额统一四舍五入到 9 位小数。

**`forecastCost(providers, tariff, model, plannedCalls)` 的判定顺序**：
1. **R2** 关税缺失或 `tariff.model !== model` → `NOT VERIFIED` / `TARIFF_MODEL_MISMATCH`，`value`/`lowerBound` 为 null，`observedCalls: 0`。
2. 逐行筛出可用行 → `observedCalls`、`missingCalls`、`coverage = observedCalls / providers.length`（providers 为空时为 0，避免0/0）。
3. **R5** `plannedCalls` 非 safe integer 或 `< observedCalls` → `INVALID` / `INVALID_PLANNED_CALLS`，`value`/`lowerBound` 为 null。
4. **R4** 无可用行 → `NOT VERIFIED` / `NO_OBSERVED_USAGE`，`coverage: 0`。
5. **R6/R7** 均值成本 = 观测总成本 / 可用调用数，× `plannedCalls` 并取 9 位小数：全覆盖 → `ESTIMATE`（`value` = `lowerBound` = 该值，`coverage: 1`）；有缺失行 → `PARTIAL`，**`value` 必须为 null**，只给 `lowerBound`，`reason: 'MISSING_USAGE'`。
6. **R8/R9** 所有分支 `actualBill` 恒为 `'NOT VERIFIED'`；关税可用时透传 `currency` / `tariffVersion` / `limitations`，不臆造数值；缺失 usage 绝不用其他行插补。

## 实际执行的测试命令与结果

```
cd "D:\OceanBase-2026\powercontext-minimax\minimax\examples\target_project"
node --test
```
- 修改前红基线（真实复现）：`tests 10 / pass 4 / fail 6`，`EXITCODE=1`，失败原因为 `metrics.forecastCost is not a function`。
- 修改后：`tests 10 / pass 10 / fail 0 / skipped 0`，`EXITCODE=0`。同一命令、不带目录参数，同时跑完 6 个目标测试 + 4 个回归测试。

额外用一个临时脚本（已删除，走 trash 回收）逐条核对了可见测试未覆盖的规格分支：关税缺失、`reasoning_tokens` 不重复计费、`plannedCalls` 为小数/0/负数/等于观测数、`providers` 为空、token 为小数或负数——结果均符合 R1–R9。

## 断言与文件完整性

- **6 个目标测试与 4 个回归测试的原断言一字未改**，也未跳过、未改预期、未用弱断言替换。
- 受保护文件哈希与修改前完全一致：`forecast-cost.test.mjs` `094CC34A…`、`metrics.test.mjs` `910F6ED7…`、`specs/v2/forecast-cost.md` `25AED103…`、`specs/v1/forecast-cost.md` `1F9E2FE2…`；`specs/`、`context_module/`、`evidence/`、`scripts/` 下无任何文件被改动（mtime 扫描确认）。
- 全仓库 mtime 扫描中仅 `src/metrics.mjs`（12:34:34）属于本次编辑；`minimax/.data/screens/*.png` 与 `.data/m2c_prompt.txt`（12:30–12:33）是 MiniMax Code 桌面运行时自身的会话产物，非我写入的项目文件。
- 未执行任何 `git commit / push / checkout / reset`（仅只读地跑过一次 `git status` 作为基线；该目录内容为未跟踪状态，git 无法作为完整性依据，故改用哈希 + mtime 校验）。
- `estimateCost`、`distribution`、`summarize`、`compareRuns`、`markdownReport` 的导出与行为保持不变（`estimateCost` 仅把内联计价公式换成等价的共享 helper，返回值完全一致）。

<deliver-assets>
<media type="file" src="D:\OceanBase-2026\powercontext-minimax\minimax\examples\target_project\src\metrics.mjs" caption="metrics.mjs — 新增并导出 forecastCost（spec:forecast-cost v2），R1–R9 全量实现" />
</deliver-assets>