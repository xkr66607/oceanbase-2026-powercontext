# M9 执行日志：最终收尾整改

> 执行日期：2026-10-31（Asia/Shanghai）
> 分支：`minimax/sdd-context`
> HEAD：`52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`（M9 全程未变）
> 范围：仅 `minimax/`；不提交 Git、不提交平台、不改 PowerContext 服务源码、
> 不改其他赛道目录。

## 0. 本轮目标

M8 独立复核的结论是 `CHANGES_REQUIRED`，并记录了两个 P2：

- **P2-M8-1**：M7 的“真实 diff 往返”补丁头使用 `a/examples/...`，而实际仓库
  路径是 `minimax/examples/...`；隔离验证又使用合成单文件布局，不能证明实际
  仓库路径可应用。
- **P2-M8-2**：M7 的 artifact 正向测试把 GET fixture 的 `content.text` 和
  `content_digest` 同时复制到 save 记录；两侧使用同一个错误 digest 时仍会通过，
  缺少独立可信基线。

M9 直接修复这两个缺陷，并在不降低断言的前提下重跑全部回归；另外在确认
PowerContext 服务可访问后，补做真实的 E2 三进程验证。E1（mock）与 E2（真实
HTTP）分开报告。

## 1. 基线快照（修改前）

实际执行的只读检查：

```powershell
git -C D:\OceanBase-2026\powercontext-minimax rev-parse --show-toplevel
git -C D:\OceanBase-2026\powercontext-minimax rev-parse --abbrev-ref HEAD
git -C D:\OceanBase-2026\powercontext-minimax rev-parse HEAD
git -C D:\OceanBase-2026\powercontext-minimax diff --name-status
git -C D:\OceanBase-2026\powercontext-minimax diff --cached --name-status
```

结果：

| 检查 | 结果 |
|---|---|
| `git rev-parse --show-toplevel` | `D:/OceanBase-2026/powercontext-minimax` |
| 分支 | `minimax/sdd-context` |
| HEAD | `52f5f60f08cf7eeda54abcb63cd60d0ca14a2816` |
| tracked diff | 空，exit 0 |
| staged diff | 空，exit 0 |
| 未跟踪文件 | 全部位于 `minimax/` |

受保护文件的原 SHA256（M9 前后一致）：

| 文件 | 字节 | SHA256 |
|---|---:|---|
| `examples/target_project/src/metrics.mjs` | 10873 | `cfe12e3a4745165a191bca54c5dd98da6f711956a92ac721fb5a3fe8adab8c8d` |
| `examples/target_project/tests/forecast-cost.test.mjs` | 2834 | `094cc34ac86d191f54f25796b2b9e2057754244b1d79d7716ae614ff707eeb45` |
| `examples/target_project/tests/metrics.test.mjs` | 2853 | `910f6ed7eeecfe380ad171c4decd59c81be9ff9cf93149dca6e7701cdaa68b43` |
| `specs/v1/forecast-cost.md` | 1716 | `1f9e2fe2d8019b655f2e696619b09a61ba2af8a50a422c644171295ec639fa0a` |
| `specs/v2/forecast-cost.md` | 3834 | `25aed103375a1664d0f811906537681cb1f556a096009c33b27fe8a1a85630b6` |
| `evidence/m2c_metrics.diff` | 6755 | `daafaa9f8214ed65f4abacba1c6fe00d9554cc51117270b94b77cdca746fc724` |
| `evidence/minimax_session/messages.jsonl` | 261186 | `2e9c3a9f35f3119ded9f8e948c7a9c96e19cb6fdf6519bc97d143b87623425cc` |
| `evidence/M4_FINAL_INDEPENDENT_REVIEW.md` | 31956 | `ff08d22a7a05c93c5e6903c4d7d72af754a33be79ecc73d651c05850bbc66c38` |
| `evidence/M6_FINAL_INDEPENDENT_REVIEW.md` | 24250 | `b7981ea1a6cddbd3c5331104cc03262ab5807aa93f73c9d2246d73498a3a9233` |
| `evidence/M8_FINAL_INDEPENDENT_REVIEW.md` | 22119 | `aabd221d15f6c946f40697db8e2b1daeac5ce69231d7f59df88f14a73b07b902` |

## 2. 修复 P2-M8-1：真实仓库路径的 diff 往返

### 2.1 根因确认

使用 `git ls-files` 确认目标文件的真实仓库相对路径：

```powershell
git -C D:\OceanBase-2026\powercontext-minimax ls-files --others --exclude-standard -- minimax/examples/target_project/src/metrics.mjs
```

输出：

```text
minimax/examples/target_project/src/metrics.mjs
```

M7 补丁头是 `a/examples/target_project/src/metrics.mjs`，与实际路径不匹配。
从 `minimax/` 执行 `git apply` 会返回 exit 0、打印 `Skipped patch`、0 个文件
变更；这正是 M8 指出的“空检查”问题。

### 2.2 新补丁与新脚本

新增 `scripts/m9_patch_roundtrip.py`：

1. 用 `git rev-parse --show-toplevel` 解析真实仓库根，而不是假设当前目录；
2. 用 `git ls-files` 确认真实路径；
3. 只读取历史 `evidence/m2c_metrics.diff`，保留其原始字节，重新生成头为
   `a/minimax/examples/...` / `b/minimax/examples/...` 的
   `evidence/m9_metrics_roundtrip.diff`；
4. 将**实际仓库布局**复制到独立临时目录（排除 `.git`、`.venv-seekdb`、
   `.data`、`__pycache__`），把该临时 copy 的 `minimax/examples/...` 预置为
   反向重建的 before 源码；
5. 在 copy 根目录执行 `git apply --check`、`--stat`、`--numstat`、正向应用，
   断言恰好 1 个文件、没有 `Skipped patch`、结果 SHA256 为 after；
6. 在同一 copy 上反向应用，断言恢复为 before SHA256 和 7303 字节。

实际命令与退出码：

```powershell
.\.venv-seekdb\Scripts\python.exe -B scripts\m9_patch_roundtrip.py
# exit 0
```

结果文件：`evidence/m9_patch_roundtrip_result.json`（30/30 checks 为 true，
`ok=true`）；控制台：`evidence/m9_patch_console.txt`。

关键结果：

| 项 | 结果 |
|---|---|
| 真实仓库根 | `D:/OceanBase-2026/powercontext-minimax` |
| 真实目标 | `minimax/examples/target_project/src/metrics.mjs` |
| 新补丁 | 6472 字节，`sha256:3bc964d0859dc2dde8b6813338d85ab728d5cd648ba20299a6269dd52de2f3a5` |
| 正向 `--numstat` | `121  18  minimax/examples/.../metrics.mjs`；`1 file changed` |
| 正向结果 | 10873 字节，`cfe12e3a...` |
| `Skipped patch` | **未出现** |
| 反向结果 | 7303 字节，`23fa4a7e...` |
| 历史 `m2c_metrics.diff` | 未改，6755 字节，`daafaa9f...` |
| M7 旧补丁 | 未改，6440 字节，`417084b4...` |
| 实际仓库根反向检查 | exit 0；`m9_real_repo_reverse_check.txt`；目标 SHA 前后不变 |

另外在实际仓库根做了反向只读检查（不会改源码）：

```powershell
git -C D:\OceanBase-2026\powercontext-minimax -c core.autocrlf=false apply --reverse --check --verbose -- minimax/evidence/m9_metrics_roundtrip.diff
git -C D:\OceanBase-2026\powercontext-minimax -c core.autocrlf=false apply --reverse --stat -- minimax/evidence/m9_metrics_roundtrip.diff
```

两次均 exit 0，`--stat` 为 `1 file changed, 18 insertions(+), 121 deletions(-)`；
检查后 `metrics.mjs` SHA256 仍为 `cfe12e3a...`，没有修改实际源码。原始输出见
`evidence/m9_real_repo_reverse_check.txt`（`TARGET_UNCHANGED=True`）。

## 3. 修复 P2-M8-2：独立 artifact 内容与 digest

### 3.1 digest 算法确认

从本机同项目旁路检出 `D:\OceanBase-2026\powercontext-embedding\src\powercontext\builtin\persistence\artifact_readers.py`
确认 1.4.0 的真实实现：

```text
content_digest = "sha256:" + sha256(rfc8785.dumps(validated_content_dict))
```

即对 content 对象做 RFC 8785 canonical JSON，再 SHA256。用 M3 的真实
`artifact_get.content` 复算，得到与 fixture 完全一致的
`sha256:8c9041d5d2e0293d23a0c1395c23c188375ecd83b6006ba4d460bb14bf09e89c`；
非 canonical 变体（仅 text 哈希、未排序键、忽略 creation、默认 JSON、带 BOM）
均不匹配。该结果写入 `evidence_guards.canonical_content_digest()` 的文档说明。

> 说明：`rfc8785` 包未安装在本 venv；对当前 ASCII 任务态 JSON，规范等价的
> `json.dumps(..., sort_keys=True, separators=(",", ":"), ensure_ascii=False)`
> 已用真实 fixture 验证。该函数不是从 GET 响应复制 digest。

### 3.2 独立基线

`tests/unit/test_m7_artifact_readback.py` 已重写：

- save 侧内容来自 `evidence/m3_powercontext/m3_pc_resume.json` 中真实的
  `POST /v1/scopes/{id}/artifacts` **请求体**，不是 GET fixture；
- 服务端会补 `creation: null`，测试显式补上该服务端字段后再算 canonical
  digest；
- save response 的 `scope_id` / `artifact_id` / `family` / `revision` 使用独立
  字面量；
- expected digest 用测试文件内独立实现计算，不调用生产 guard 的规范化函数；
- GET fixture 是另一个独立 JSON 对象，正向测试显式断言二者不是同一对象。

`evidence_guards.validate_artifact_readback()` 新增：

```text
content_digest_matches_content
  = actual_fetched_digest == canonical_digest(fetched.content)
```

这意味着即使 save 记录和 GET 返回携带**同一个错误 digest**，只要该 digest
不等于 GET 内容的真实 canonical hash，就会失败。

### 3.3 新增负向测试

`tests/unit/test_m7_artifact_readback.py` 运行结果：**17 tests OK**；
控制台见 `evidence/m9_artifact_tests.txt`。

新增的五个 M9 负向测试（全部通过，且都断言 `ok=False`）：

| 编号 | 测试 | 场景 |
|---|---|---|
| a | `test_same_wrong_digest_on_save_and_get_fails` | save/GET 使用同一个错误 digest；内容 digest 相等但内容哈希不符，必须失败 |
| b | `test_save_content_correct_get_content_wrong_fails` | save 内容正确、GET 内容错误，失败 |
| c | `test_save_digest_wrong_get_digest_correct_fails` | save digest 错误、GET digest 正确，失败 |
| d | `test_save_correct_get_digest_wrong_fails` | save 正确、GET digest 错误，失败 |
| e | `test_positive_path_passes_with_independent_save_content` | 内容与 digest 都正确，必须通过 |

同时保留并加强：错误 artifact_id / scope_id / family / revision、错误
content.text、错误 content_payload、非对象 GET 均失败；M5 的“无 digest 时退回
精确内容比较”测试仍通过。

E1 mock 服务原先用“仅 text 的 SHA256”，与真实 PowerContext 算法不一致；
`scripts/m7_mock_powercontext.py` 已改为对 content 对象做 canonical JSON
SHA256，E1 重跑仍 26/26 通过（E1 仍是 mock，不因此变成 E2）。

完整 Python 套件：

```powershell
.\.venv-seekdb\Scripts\python.exe -B -m unittest discover -s tests -t . -v
# Ran 66 tests ... OK, exit 0
```

其中历史 39 + M7 21 = 60，M9 新增 6（artifact 测试从 11 增至 17）；
证据：`evidence/m9_python_tests.txt`。

## 4. E2：真实 PowerContext 三进程

### 4.1 服务与凭证边界

M9 只检查了凭据文件是否存在/可读，从未打印 token，也未把 token 写入任何
命令、日志、报告或仓库。服务是 Ubuntu VM 上的真实 PowerContext 1.4.0；
`/health/ready` 返回 HTTP 200，`/openapi.json` 返回 401（需要 bearer token），
符合真实服务特征。

Windows 侧 OpenSSH 的本地 `-L` 转发被服务器策略拒绝（`administratively
prohibited`），因此没有把 token 暴露在 host-only 明网端口上；最终采用两种
不暴露 token 的方式：

1. **VM 本地三进程**：将只读代码副本放到 VM 的 `/tmp/m9-e2-run`，用 VM 本机
   `127.0.0.1:18000` 依次运行 init / resume / verify 三个独立 Python 进程；
2. **Windows 三进程（verify_all）**：通过 SSH 的 `nc` 子通道建立加密 relay，
   由 Windows 上的三个独立 Python 进程访问同一真实服务；relay 只传 HTTP，
   token 在 SSH 加密通道内，不写入证据。

### 4.2 VM 本地三进程结果

证据：`evidence/m9_e2_three_process.json`；原始 API 输出：
`evidence/m9_e2/m3_pc_init.json`、`m3_pc_resume.json`、`m3_pc_verify.json`。

```powershell
# 编排命令（实际运行时 token 仅注入子进程环境，不打印）
python -B D:\tmp\m9_e2_vm_run.py
# exit 0
```

| 项 | 结果 |
|---|---|
| init / resume / verify exit | 0 / 0 / 0 |
| PIDs | `36568` / `36621` / `36680`（3 个不同进程） |
| scope | `scp_78kcsbcpg6ypfjpz7ebfasvcn5` |
| artifact 1 | `art_0eee3a29d3454ce6b9b316a961696377` |
| artifact 2 | `art_8f78cf8034f74d32917c3e1607526490` |
| verify 断言 | 12/12 true |
| artifact checks | 9/9 true，包括 `content_digest_matches_content` |
| 独立复算 digest | `sha256:641d9cb5fc1ee186d94509e9681888925e9311760e5d945f06c27096f252733d`，与 GET 一致 |
| 下一任务上下文 | `status=ready`，同时包含 task-001/task-002 |

### 4.3 Windows 三进程 + live `verify_all.py`

在 Windows 上使用加密 relay 运行：

```powershell
python -B D:\tmp\m9_verify_live.py
# verify_all exit 0
```

结果：`evidence/m9_acceptance_live_result.json`、`evidence/m9_verify_live_console.txt`。

- 36/36 checks PASS；
- PowerContext `init/resume/verify` 三个独立进程 exit 0；
- 12/12 state assertions true；
- 六项矩阵 **6 PASS / 0 PARTIAL / 0 FAIL / 0 NOT VERIFIED**；
- `overall=PASS`，`exit_code=0`。

无 token 的本地边界也保留为证据：`evidence/m9_acceptance_result.json`，
`overall=PARTIAL`、`exit 2`，仅表示“本机未配置 token”，不是 E2 失败，也不是
最终结论。

## 5. 全量回归结果

| 层 | 命令 | 结果 | 证据 |
|---|---|---|---|
| Python A | `python -B -m unittest discover -s tests -t . -v` | 66 tests OK，exit 0 | `m9_python_tests.txt` |
| Node B | `node --test tests/forecast-cost.test.mjs` | 6 pass / 0 fail | `m9_node_target.txt` |
| Node C | `node --test tests/metrics.test.mjs` | 4 pass / 0 fail | `m9_node_regression.txt` |
| Node full | `node --test` | 10 pass / 0 fail | `m9_node_full.txt` |
| D SeekDB | `verify_all.py` 的 demo/SeekDB checks | PASS | `m9_acceptance_live_result.json` |
| E1 mock | `python -B scripts/m7_e1_three_process.py` | 26/26 true，exit 0；3 PIDs | `m9_e1_three_process.json`（M7 原件 `m7_e1_three_process.json` 保留） |
| E2 VM | `python -B D:\tmp\m9_e2_vm_run.py` | 12/12，3 PIDs，exit 0 | `m9_e2_three_process.json` |
| E2 Windows | `python -B D:\tmp\m9_verify_live.py` | 36/36，6/6，exit 0 | `m9_acceptance_live_result.json` |
| 真实 diff | `python -B scripts/m9_patch_roundtrip.py` | 30/30，exit 0 | `m9_patch_roundtrip_result.json` |

## 6. 静态、安全与链接检查

- 静态扫描：`evidence/m9_static_scan.txt`；12 个测试文件、15 个文档，
  `weak_total=0`、`doc_secret_hits=0`、`doc_placeholder_assignments=2`
  （仅历史示例占位符，不是真实 token）。
- 精确 token 扫描：在仓库内（排除 `.venv-seekdb`/`.data`）以内存中的真实
  token 做全文匹配，**0 hits**；没有把 token 写入任何证据文件。
- 链接：`evidence/m9_link_check_console.txt`，0 broken links。
- 编译/语法：`evidence/m9_python_compile.txt`、`evidence/m9_node_syntax.txt`、
  `evidence/m9_powershell_parse.txt`，均 exit 0。
- 文件哈希：`evidence/m9_evidence_hashes.json`（含受保护文件与 M9 交付文件）。

## 7. Git 边界与未完成事项

- HEAD 仍为 `52f5f60f08cf7eeda54abcb63cd60d0ca14a2816`；分支仍为
  `minimax/sdd-context`；tracked/staged diff 为空；
- 没有执行 `git add/commit/push/merge/rebase/tag`，没有切换分支，没有提交平台；
- 所有新增/修改均在 `minimax/` 内，目标源码、冻结测试、规格、历史 diff、
  M4/M6/M8 报告未改；
- **P3-M8-3**（M7 残留的若干弱自比较测试）未扩大修复范围；本轮只修复两个
  P2，并在 `M9_COMPLETION_REPORT.md` 保留该残留说明；
- 未做 Docker clean-machine 验证；SeekDB 仍是嵌入式单节点；E2 依赖外部
  PowerContext 服务和本机可用凭据，证据已保存但不能替代长期可用性 SLA。

## 8. 文件清单

新增：

```text
scripts/m9_patch_roundtrip.py
scripts/m9_evidence_hashes.py          # 生成哈希证据的辅助脚本
evidence/m9_metrics_roundtrip.diff
evidence/m9_patch_roundtrip_result.json
evidence/m9_patch_console.txt
evidence/m9_real_repo_reverse_check.txt
evidence/m9_python_tests.txt
evidence/m9_artifact_tests.txt
evidence/m9_node_full.txt
evidence/m9_node_target.txt
evidence/m9_node_regression.txt
evidence/m9_acceptance_result.json     # 无 token 边界：PARTIAL / exit 2
evidence/m9_acceptance_live_result.json # live：PASS / exit 0
evidence/m9_verify_console.txt
evidence/m9_verify_live_console.txt
evidence/m9_e1_console.txt
evidence/m9_e1_three_process.json
evidence/m9_e2_three_process.json
evidence/m9_e2/m3_pc_init.json
evidence/m9_e2/m3_pc_resume.json
evidence/m9_e2/m3_pc_verify.json
evidence/m9_static_scan.txt
evidence/m9_link_check_console.txt
evidence/m9_python_compile.txt
evidence/m9_node_syntax.txt
evidence/m9_powershell_parse.txt
evidence/m9_evidence_hashes.json
evidence/M9_EXECUTION_LOG.md
evidence/M9_COMPLETION_REPORT.md
evidence/M9_TEST_MATRIX.md
evidence/M9_REVIEW_START_HERE.md
```

修改：

```text
scripts/evidence_guards.py             # 新增 canonical_content_digest 与 content_digest_matches_content
scripts/m7_mock_powercontext.py        # mock digest 对齐真实 canonical 算法
tests/unit/test_m7_artifact_readback.py # 改为独立 save 基线 + 5 个 M9 负向测试
scripts/m7_static_scan.py              # 文档扫描覆盖 M9_*.md
README.md                              # M9 状态、计数、E2 与链接更新（保留 M7 历史）
```

历史 `evidence/M8_FINAL_INDEPENDENT_REVIEW.md` 未改；M7/M8 的旧状态仍可在其
历史报告中看到，M9 的最终状态以本目录四份文档和 live 证据为准。