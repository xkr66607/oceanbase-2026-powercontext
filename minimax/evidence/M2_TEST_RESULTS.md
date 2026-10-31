# M2-C — 红基线、目标测试、回归测试与测试完整性证据

- **阶段状态：PASS**
- 目标工程：`minimax/examples/target_project`
- 测试命令（全量，不带目录参数，Node v24）：`node --test`
- 机器可读测试完整性扫描：[m2c_test_integrity.json](m2c_test_integrity.json)
- 原始输出：
  - 红基线（MiniMax 会话内，修改前）[m2c_red_baseline_session.txt](m2c_red_baseline_session.txt)
  - 绿结果（MiniMax 会话内，修改后）[m2c_minimax_test_output.txt](m2c_minimax_test_output.txt)
  - DeepSeek 独立复核：[tests/m2c-final-node-test.txt](tests/m2c-final-node-test.txt)
  - 目标 6 项：[tests/m2c-target-six.txt](tests/m2c-target-six.txt)
  - 回归 4 项：[tests/m2c-regression-four.txt](tests/m2c-regression-four.txt)
  - Python 13 项：[tests/m2c-python-tests.txt](tests/m2c-python-tests.txt)

## 1. 红基线（修改前）

MiniMax Code 在修改任何文件之前，自己执行了：

```powershell
cd D:\OceanBase-2026\powercontext-minimax\minimax\examples\target_project
node --test
```

原始输出（摘要，完整见 [m2c_red_baseline_session.txt](m2c_red_baseline_session.txt)）：

```text
✖ forecastCost is implemented
✖ complete coverage produces one exact planned-call estimate
✖ incomplete coverage is partial and never an exact value
✖ no observed usage is NOT VERIFIED rather than a fabricated number
✖ planned calls below observed calls are rejected as invalid
✖ tariff/model mismatch is NOT VERIFIED even with valid usage
✔ nearest-rank excludes unobserved data and keeps real zero
✔ usage gaps stay missing, reasoning is not added to output, and fixture is not accuracy
✔ old incompatible evidence and new failures cannot become claimed improvement
✔ nominal cost respects Beijing hours, missing usage, and no duplicate reasoning charge

ℹ tests 10
ℹ pass 4
ℹ fail 6
ℹ skipped 0
ℹ todo 0
EXITCODE=1
```

失败原因不是测试环境问题，而是 `metrics.forecastCost is not a function`（`undefined` 而不是 `function`）。这对应目标文件里确实**没有** `forecastCost` 的实现。

> **状态说明：** `RED BASELINE` 是测试证据，不是正式验收状态。正式官方六项中的“改码有效”在绿结果出现后才判为 PASS。

## 2. 绿结果（修改后）

MiniMax 修改完成后，执行同一个命令：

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
ℹ skipped 0
ℹ todo 0
EXITCODE=0
```

DeepSeek 独立复核（不是复用 MiniMax 进程内缓存）：

```text
$ node --test
ℹ tests 10
ℹ pass 10
ℹ fail 0
ℹ skipped 0
ℹ todo 0
[exit code: 0]
```

### 六项目标测试（逐项）

来自 [tests/m2c-target-six.txt](tests/m2c-target-six.txt)：

| # | 测试 | 结果 |
|---:|---|---|
| 1 | `forecastCost is implemented` | ✔ pass |
| 2 | `complete coverage produces one exact planned-call estimate` | ✔ pass |
| 3 | `incomplete coverage is partial and never an exact value` | ✔ pass |
| 4 | `no observed usage is NOT VERIFIED rather than a fabricated number` | ✔ pass |
| 5 | `planned calls below observed calls are rejected as invalid` | ✔ pass |
| 6 | `tariff/model mismatch is NOT VERIFIED even with valid usage` | ✔ pass |

`tests 6 / pass 6 / fail 0 / skipped 0 / todo 0`，退出码 `0`。

### 回归测试（逐项）

来自 [tests/m2c-regression-four.txt](tests/m2c-regression-four.txt)：

| # | 测试 | 结果 |
|---:|---|---|
| 1 | `nearest-rank excludes unobserved data and keeps real zero` | ✔ pass |
| 2 | `usage gaps stay missing, reasoning is not added to output, and fixture is not accuracy` | ✔ pass |
| 3 | `old incompatible evidence and new failures cannot become claimed improvement` | ✔ pass |
| 4 | `nominal cost respects Beijing hours, missing usage, and no duplicate reasoning charge` | ✔ pass |

`tests 4 / pass 4 / fail 0 / skipped 0 / todo 0`，退出码 `0`。

### Python 侧测试

```powershell
cd D:\OceanBase-2026\powercontext-minimax\minimax
python -B -m unittest discover -s tests -t . -v
```

实际结果：

```text
Ran 13 tests in 0.004s
OK
[exit code: 0]
```

13/13 通过，覆盖规格版本替换、上下文 bundle、API 合同和 M1 端点表。

## 3. 测试文件未被修改、跳过或弱化

### 3.1 文件哈希

| 文件 | SHA256 | 是否变化 |
|---|---|---|
| `tests/forecast-cost.test.mjs` | `094cc34ac86d191f54f25796b2b9e2057754244b1d79d7716ae614ff707eeb45` | 未变化 |
| `tests/metrics.test.mjs` | `910f6ed7eeecfe380ad171c4decd59c81be9ff9cf93149dca6e7701cdaa68b43` | 未变化 |

目标测试 6 项、回归测试 4 项，均为原有测试文件；没有新增“通过用的替代测试”，没有删除原测试。

### 3.2 静态扫描

[m2c_test_integrity.json](m2c_test_integrity.json) 使用正则扫描两个测试文件：

| 检查项 | `forecast-cost.test.mjs` | `metrics.test.mjs` |
|---|---:|---:|
| `test(...)` 声明数 | 6 | 4 |
| `assert.` 调用数 | 30 | 13 |
| `test.skip` / `it.skip` / `describe.skip` | 0 | 0 |
| `test.only` / `it.only` / `describe.only` | 0 | 0 |
| `TODO` | 0 | 0 |
| `assert.ok(true)` | 0 | 0 |
| `assert.equal/strictEqual(true, true)` | 0 | 0 |

没有 `skipped`、没有 `todo`、没有 `only`，也没有把断言替换成恒真断言。`skipped 0` / `todo 0` 同时出现在 Node 的完整输出和两个子集输出中。

### 3.3 断言数量为什么不是“越少越好”

- 目标测试 6 项包含 **30 个 `assert.` 调用**，覆盖完整覆盖、部分覆盖、无可用行、plannedCalls 非法、tariff/model 不匹配等分支。
- 回归测试 4 项包含 **13 个 `assert.` 调用**，覆盖 `distribution`、`estimateCost`、`summarize`、`compareRuns` 等既有行为。
- 这些数量与 M1 阶段记录一致；测试文件哈希与基线完全一致。

## 4. 受保护文件与目标文件

| 文件 | 当前 SHA256 | 结论 |
|---|---|---|
| `src/metrics.mjs` | `cfe12e3a4745165a191bca54c5dd98da6f711956a92ac721fb5a3fe8adab8c8d` | 唯一预期修改 |
| `tests/forecast-cost.test.mjs` | `094cc34ac86d191f54f25796b2b9e2057754244b1d79d7716ae614ff707eeb45` | 未修改 |
| `tests/metrics.test.mjs` | `910f6ed7eeecfe380ad171c4decd59c81be9ff9cf93149dca6e7701cdaa68b43` | 未修改 |
| `specs/v1/forecast-cost.md` | `1f9e2fe2d8019b655f2e696619b09a61ba2af8a50a422c644171295ec639fa0a` | 未修改 |
| `specs/v2/forecast-cost.md` | `25aed103375a1664d0f811906537681cb1f556a096009c33b27fe8a1a85630b6` | 未修改 |

MiniMax 在会话内自己做了 mtime 扫描，结论是仅 `src/metrics.mjs`（12:34:34）属于本次编辑；DeepSeek 复核使用文件哈希，结果一致。

## 5. `estimateCost` 重构等价性

MiniMax 为复用计价规则，把 `estimateCost` 的内联公式抽成 `usableUsage` / `rowCost` / `roundMoney`。这会让“回归通过”变得不够有说服力，因此额外做了等价性验证：

- 证据：[m2c_estimate_equivalence.json](m2c_estimate_equivalence.json)
- 8 个用例：空输入、忙/闲时、缺失 usage、非法 `startedAt`、负 token、reasoning token、model 不匹配、无 tariff
- 旧实现 vs 新实现逐字段比较：`compared = 8`，`mismatches = []`，`all_equal = true`

结论：重构没有改变 `estimateCost` 的返回行为。

## 6. 正式判定

| 项目 | 判定 | 依据 |
|---|---|---|
| 修改前存在真实失败 | **PASS（测试证据）** | 6 failed / 4 passed / exit 1；`forecastCost is not a function` |
| 同一组目标测试修改后全绿 | **PASS** | 6/6 pass；exit 0 |
| 回归测试全绿 | **PASS** | 4/4 pass；exit 0 |
| 全量 Node 测试 | **PASS** | 10/10 pass；exit 0 |
| Python 上下文测试 | **PASS** | 13/13；exit 0 |
| 测试未被改/跳过/弱化 | **PASS** | 哈希不变；0 skip/only/todo/weak pattern |

**结论：PASS。** 红基线是真实失败，绿结果是同一测试集在实现完成后的真实通过；目标测试、回归测试、Python 测试全部通过，未发现改测试、跳过、删除断言或改期望值。