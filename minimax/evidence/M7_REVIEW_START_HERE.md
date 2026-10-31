# M7 复核入口（先读这一页）

- 项目：`D:\OceanBase-2026\powercontext-minimax`
- 分支：`minimax/sdd-context`
- HEAD：`52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`
- 日期：2026-10-31
- M7 状态：整改完成，等待 M8 授权；**不做平台提交**。
- 总体验收：**PARTIAL**，不是 ACCEPTED。

## 一句话结论

M6 指出的 **真实 diff 空检查、状态自比较、artifact 同源响应、缺少 family
负向、缺少真实三进程** 已在 M7 修复并留有可复跑证据；A/B/C/D/E1 通过。
但真实 PowerContext（E2）因无 token 仍是 **NOT VERIFIED**，所以不能写“全部
通过”。

## 建议阅读顺序

1. 本页（2 分钟）；
2. [M7_COMPLETION_REPORT.md](M7_COMPLETION_REPORT.md)（结论 + 8 个回答）；
3. [M7_TEST_MATRIX.md](M7_TEST_MATRIX.md)（A/B/C/D/E1/E2 分层）；
4. [M7_EXECUTION_LOG.md](M7_EXECUTION_LOG.md)（命令、根因、字节哈希）；
5. 按需打开原始证据：
   - [m7_patch_roundtrip_result.json](m7_patch_roundtrip_result.json)
   - [m7_e1_three_process.json](m7_e1_three_process.json)
   - [m7_acceptance_result.json](m7_acceptance_result.json)
   - [m7_python_tests.txt](m7_python_tests.txt)
   - [m7_e2_no_token.txt](m7_e2_no_token.txt)
   - [m7_hash_check.json](m7_hash_check.json)

## M6 发现项关闭情况

| M6 发现 | M7 处理 | 证据 | 状态 |
|---|---|---|---|
| P2-M6-1：`git apply` exit 0 但 `Skipped patch` / 0 files | 诊断根因；生成相对路径补丁；独立副本真实前向/反向应用；原始 diff 不动 | `m7_original_git_apply_diagnostic.json`、`m7_patch_roundtrip_result.json` | **CLOSED** |
| P2-M6-2：`deepcopy(expected)` 自比较 | 独立 expected + 真实序列化/反序列化 fetched；8 个字段负向 | `test_m7_state_recovery.py` 9 tests | **CLOSED** |
| P2-M6-2：artifact 为同一 GET 自比较、无 family 负向 | 独立 save/get 响应；11 tests，含 family 负向 | `test_m7_artifact_readback.py` | **CLOSED** |
| P2-M6-2：没有 3 进程测试 | E1 真实 3 个 OS 子进程 + mock HTTP | `m7_e1_three_process.json` | **CLOSED（仅 E1）** |
| P3-M6-3：M5 文档数量/弱断言表述错误 | M5 三份文档逐条加 **[M7 更正]**；4 个 M5 文档 + README 澄清 | `M5_EXECUTION_LOG.md`、`M5_TEST_MATRIX.md`、`M5_COMPLETION_REPORT.md` | **CLOSED** |

## 关键数字（可复跑）

- Python：`Ran 60 tests ... OK`，exit 0（M7 新增 21 条）。
- Node：全量 10/10；目标 6/6；回归 4/4。
- `verify_all`：33 checks = 32 PASS + 1 NOT VERIFIED；六项矩阵 5 PASS + 第 5 项
  NV；`overall=PARTIAL`，exit 2。
- 真实 diff：新补丁 6440 B，前向 10873 B / `cfe12e3a...`，反向 7303 B /
  `23fa4a7e...`；每次 1 个文件，无 `Skipped patch`；16/16 checks；反向副本的来源
就是正向应用结果（`reverse_source_is_forward_result=true`）。
- E1：26/26 checks；3 个唯一 PID；task-002 的 context 指向 task-001 的
  artifact；`real_powercontext_api=false`、`e2_verified=false`。
- E2：没有 token；M3 init exit 1；保持 **NOT VERIFIED**。
- 受保护文件：9 个 SHA256/大小全部匹配；目标源码 10873 B /
  `cfe12e3a...`；M4/M6 报告、messages、冻结测试、v1/v2 规格、原始 diff 未改。
- 静态扫描：12 个测试文件 weak_total=0；真实 secret=0；占位 token=2。
- 链接检查：36 个 Markdown / 0 broken（见 `m7_link_check_console.txt`）。

## 复核时必须确认的五件事

1. **不要把 exit 0 当作 `git apply` 通过**：补丁必须实际落盘并核对字节；
   `Skipped patch` 必须为 false。
2. **state 的 expected 与 fetched 必须是两个对象**：一个来自显式字面量，一个
   来自真实序列化/反序列化；不能再出现 `deepcopy(expected)`。
3. **artifact 的 save 与 get 必须独立**：不能把同一个 GET 对象同时当 record 和
   fetched；`family` 负向必须能失败。
4. **E1 ≠ E2**：E1 的 mock HTML/JSON 服务不是 PowerContext；E1 的 3 PID 只证明
   OS 进程独立，不证明真实 API 可用。
5. **M5 旧结论只作历史**：M5 的 `git apply` 行、state 自比较、“0 弱断言”表述
   已加更正；不能再用 M5 的旧行作为当前证据。

## 可复跑的验证命令（在 `minimax/`）

```powershell
$py = ".\.venv-seekdb\Scripts\python.exe"
& $py -B -m unittest discover -s tests -t . -v
& $py -B scripts/verify_all.py --output evidence/m7_acceptance_result.json
& $py -B scripts/m7_patch_roundtrip.py
& $py -B scripts/m7_e1_three_process.py --output evidence/m7_e1_three_process.json
& $py -B scripts/check_evidence_links.py
& $py -B -m compileall -q context_module scripts tests
& $py -B scripts/m7_static_scan.py --output evidence/m7_static_scan.txt
& $py -B scripts/m7_hash_check.py --output evidence/m7_hash_check.json
```

`verify_all` 无 token 时为 exit 2 / 33 checks，这是预期的 PARTIAL；有 token 时
可增加 3 个 PowerContext 子检查，但本轮**没有**执行，不能声称已执行。

## 八个问题的直接回答

1. Real-diff 真正应用并反向应用：**是**。
2. 状态恢复自比较已消除：**是**。
3. Artifact GET 使用独立 save/read 响应：**是**。
4. `family` 负向测试通过：**是**。
5. 三进程测试使用独立 OS 进程：**是，仅 E1**。
6. E1/E2 明确区分：**是**。
7. 真实 PowerContext API 通过：**否，NOT VERIFIED**。
8. 达到最终独立复核条件：**输入条件达到；但整体仍是 PARTIAL，不是验收 PASS**。

完整措辞和每条证据见
[M7_COMPLETION_REPORT.md](M7_COMPLETION_REPORT.md) 第 4 节。

## M8 前的停止点

M7 已完成，不再迭代。等待 M8 授权后再决定是否执行真实 E2（需要真实 token
与可达服务）。在授权前不提交平台、不修改历史、不切换分支。