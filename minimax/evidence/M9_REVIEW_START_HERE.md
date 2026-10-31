# M9 复核入口（M10 最终独立复核）

> **状态：READY FOR M10 FINAL INDEPENDENT REVIEW。**
> 不是“已提交比赛平台”，也不是“已获得最终验收”；Git 收尾仍等待用户明确授权。

## 1. 五分钟结论

M9 修复了 M8 的两个 P2：

1. **真实 diff 用实际仓库路径**：新补丁头是 `a/minimax/...`，在完整实际仓库
   布局的 copy 中正向应用恰好 1 个文件、无 `Skipped patch`，结果为
   `cfe12e3a...`；反向恢复 `23fa4a7e...`。真实仓库根也做了反向
   `--check/--stat`，未改源码。
2. **artifact digest 有独立基线**：save 内容来自真实 `POST /artifacts` 请求，
   expected digest 由 RFC 8785 canonical JSON 独立计算；guard 新增
   `content_digest_matches_content`，因此 save/GET 同一个错误 digest 也会失败。

随后重跑：

- Python **66/66 OK**；
- Node **10/6/4 全绿**；
- E1 mock 三进程 **26/26**；
- E2 真实 PowerContext：VM 本地 3 进程 **12/12**，Windows 3 进程 live
  `verify_all` **36/36、官方六项 6/6 PASS**；
- 真实 diff 30/30 checks；
- 静态扫描/链接/编译/哈希/精确 token 扫描全部通过。

**官方六项最终状态：6 PASS / 0 PARTIAL / 0 FAIL / 0 NOT VERIFIED。**

## 2. 十分钟证据路线

按顺序打开：

1. `M9_COMPLETION_REPORT.md` — 结论、七问答复、边界；
2. `M9_TEST_MATRIX.md` — 分层测试矩阵、a–e 负向测试、官方六项；
3. `M9_EXECUTION_LOG.md` — 实际命令、退出码、修复细节；
4. `m9_patch_roundtrip_result.json` — 30 个真实-diff checks；
5. `m9_metrics_roundtrip.diff` — 补丁头与内容；
6. `tests/unit/test_m7_artifact_readback.py` — 独立 save 基线与 a–e；
7. `scripts/evidence_guards.py` — `canonical_content_digest()` 与
   `content_digest_matches_content`；
8. `m9_e2_three_process.json` — E2 VM 三进程 PIDs/断言/digest；
9. `m9_acceptance_live_result.json` — E2 Windows live 36/36 与六项矩阵；
10. `M8_FINAL_INDEPENDENT_REVIEW.md` — 被修复 P2 的历史裁决（保持原样）。

## 3. 复核者检查清单

| # | 检查 | 期望 | 证据 |
|---|---|---|---|
| 1 | HEAD/分支未变 | `52f5f60f...` / `minimax/sdd-context` | `git rev-parse HEAD` |
| 2 | tracked/staged diff 为空 | 空 | `git diff` / `git diff --cached` |
| 3 | 目标源码冻结 | `cfe12e3a...` | `m9_evidence_hashes.json` |
| 4 | 冻结测试/规格/历史 diff 未改 | 见哈希表 | `m9_evidence_hashes.json` |
| 5 | 真实 diff 路径正确 | `a/minimax/...`、1 file、无 skip | `m9_patch_roundtrip_result.json` |
| 6 | 反向恢复 before | `23fa4a7e...`、7303 B；真实仓库根检查 SHA 不变 | `m9_patch_roundtrip_result.json` + `m9_real_repo_reverse_check.txt` |
| 7 | artifact baseline 非 GET | POST 请求体 | `test_m7_artifact_readback.py` |
| 8 | 同一错误 digest 必须失败 | a 测试 PASS 且 `ok=False` | `m9_python_tests.txt` |
| 9 | 其余 a–e 负向/正向 | 全部 PASS | 同上 |
| 10 | E1 是 mock，不冒称 E2 | `mock_http_service=true`、`real_powercontext_api=false` | `m9_e1_three_process.json`（M7 原件保留） |
| 11 | E2 真实服务三进程 | 3 PIDs、12/12、exit 0 | `m9_e2_three_process.json` |
| 12 | E2 live 六项 | 36/36、6/6、overall PASS | `m9_acceptance_live_result.json` |
| 13 | 无 token 泄漏 | 0 hits | 本目录报告 §安全；`m9_static_scan.txt` |
| 14 | 未做 Git 提交 | 无 commit/push/tag | `git reflog` / 状态 |

## 4. 复现命令（评审核对）

```powershell
Set-Location D:\OceanBase-2026\powercontext-minimax\minimax

# 基线
git -C .. rev-parse HEAD
git -C .. diff --name-status
git -C .. diff --cached --name-status

# Python（预期 66 tests OK）
.\.venv-seekdb\Scripts\python.exe -B -m unittest discover -s tests -t . -v

# Node（预期 10/6/4）
Set-Location .\examples\target_project
node --test
node --test tests\forecast-cost.test.mjs
node --test tests\metrics.test.mjs
Set-Location ..\..

# 真实 diff（预期 30/30，exit 0）
.\.venv-seekdb\Scripts\python.exe -B scripts\m9_patch_roundtrip.py

# E1 mock（预期 26/26，exit 0；不是 E2）
.\.venv-seekdb\Scripts\python.exe -B scripts\m7_e1_three_process.py
```

无 token 时：

```powershell
.\.venv-seekdb\Scripts\python.exe -B scripts\verify_all.py --output evidence\m9_acceptance_result.json
# 预期 PARTIAL / exit 2；这是环境边界，不是 E2 失败
```

有真实服务/凭据时：

```powershell
.\.venv-seekdb\Scripts\python.exe -B scripts\verify_all.py --require-powercontext --output evidence\m9_acceptance_live_result.json
# 预期 36/36 checks、6/6 matrix、PASS / exit 0
```

## 5. 不应接受的替代证据

- 不能用 **E1 mock** 的 3 个 PID 代替 E2；
- 不能用 **M7** 的 `a/examples/...` 合成路径补丁代替 M9 实际路径补丁；
- 不能用 **M8 之前** 的 artifact 自比较正向测试代替 a–e 负向测试；
- 不能用无 token 的 `PARTIAL` 结果代替 live `PASS`，也不能反过来把
  live `PASS` 写成“本机无 token 也 PASS”；
- 不能把“已通过 M9 整改”写成“已提交平台/已最终获奖”。

## 6. 最终判定

| 项 | 判定 |
|---|---|
| M8 P2-M8-1 | **FIXED**（真实仓库路径、forward/reverse、30/30） |
| M8 P2-M8-2 | **FIXED**（独立 POST 基线、canonical digest、a–e） |
| A/B/C/D | **PASS** |
| E1（mock） | **PASS**（26/26；不等于 E2） |
| E2（真实） | **PASS**（VM 12/12；Windows 36/36；6/6） |
| 官方六项 | **6 PASS / 0 PARTIAL / 0 FAIL / 0 NOT VERIFIED** |
| 最终独立复核 | **READY** |
| Git/平台提交 | **未执行，等待授权** |

M10 复核建议优先处理 P3-M8-3（M7 残留的弱自比较测试）；它不是 M9 两个 P2
的阻塞项，但决定最终质量是否还需要一轮小修。若 M10 要求继续修，应保持本文件
中的历史证据不动，只新增 M10 证据。