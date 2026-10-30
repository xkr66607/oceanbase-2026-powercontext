# PDF 页面检索修复与验证报告

状态：**LOCAL_FIX_COMPLETE，等待独立只读审核**。官方提测仍为 **BLOCKED**。

## Git 与范围

- 目录：`D:\OceanBase-2026\powercontext-pdf`。
- 分支：`competition/source-03-pdf`。
- 修复前：`c6a5ba8d7af00fae8b38a2e539fa3c333d248ea4`；开始时工作区干净，远端跟踪引用落后 4 个提交。没有 fetch，故这只是本地保存的远端状态。
- 本报告记录的修复提交为 `b83704ea60299d40cba14140aa088281487877d1`；后续仅修正文档说明不会改变此处历史测试所对应的代码版本。
- 产品/测试修改只有：`src/powercontext/sources/pdf_pages.py`、`scripts/verify_pdf_pages.py`、`tests/test_pdf_pages.py`、`tests/test_pdf_structure.py`、新增 `tests/test_verify_pdf_pages.py`。
- 附带本目录验证报告、原始日志、命令、扫描 JSON、复现脚本及 manifest。保留历史证据，没有修改官方 acceptance、冻结数据、依赖或其他 worktree；没有 push、merge、tag、PR 或官方提测。

## 六项问题处理

### HIGH-1：精确 xref 偏移 — 完成

`pdf_pages.py:968` 的偏移检查不再跳过空白、换行或注释。startxref、Prev 和 XRefStm 必须直接指向 xref 的 `x` 或间接 xref stream 对象头数字，同时检查 token 边界，拒绝落在对象号中间的指针，之后仍由 pypdf 校验完整目标结构。没有启用任何换行纠偏例外，没有扫描回退旧 revision。原始 cause 保留。

原有 12 个 table/stream/hybrid × prefix 参数样例全部保留：无 prefix 的合法控制仍通过；9 个原先自动纠偏的 prefix 样例改为明确断言拒绝。这是依照此次要求收紧损坏判定，不是删除测试或跳过失败。另验证 Prev 指向旧 revision 前空白/注释、错误 companion 偏移，以及较新 free revision 不被旧 live 对象覆盖。

### HIGH-2：hybrid classic free 与 companion type-2 — 完成

`_read_standard_xref_table` 记录本次 classic table 新增的对象集合。`_read_xref_subsections` 仅允许 companion stream 覆盖这个集合中的条目；已经由较新 revision 确定的对象不能覆盖。相同 revision 中 stream 条目优先于 classic 占位；stream 对象 generation 为 0。没有取消 free、absent、generation 或对象头检查。

真实字节样例把 Page 3 放入 ObjStm 8，classic 将 3 标为 free，companion 对 3 给出实际 type-2 条目，最终读取第一页正文。并分别验证 companion free、引用 generation 不符、较新 revision free 均按特定原因拒绝。该样例不是空 Index 的伪 hybrid。

### MEDIUM-1：完整检索工作量预算 — 完成（策略待官方确认）

上限：256 次 search；10,240 个原始 hit occurrence（去重前计数，等于 256×40）；10,240 次 get；每条回查记录最多 256 个 sources。每次 search 返回数还不得超过请求 limit（decisive 40、ordering 10）。先检查长度再处理候选，去重后最多 10,240 项参与排序；重复候选只回查一次；非页候选同样消耗 get 预算。来源列表超限在遍历前拒绝。

超限抛 ValueError，不静默截去原词或超额结果，不返回已积累的部分 citation。小于等于预算的既有 RRF、概念扩展和候选深度不变。没有内部墙钟 timeout；search/get 等待期间的 CancelledError 向上传播。

测试实际执行 256×40 个非空 hits：不同候选会达到 10,240 次 get；重复候选仅 40 次 get。另覆盖响应超额、总候选超额、get 超额、非页来源 fan-out 和 get 阶段取消。get 超额测试把预算降为 2，先积累有效 citation 再超限，确认最终抛错；真实 10,240 边界另有未降预算测试。原 256/257 边界保留。

这些预算限制本函数的调用和响应处理规模，不保证 Memory 内部查询成本、任意输入长度或墙钟耗时。超过 256 词的问题明确拒绝；策略尚未获官方认可，不宣称符合未知的官方问题长度规则。

### MEDIUM-2：XRefStm 循环 — 完成

统一登记 classic/stream 的精确偏移；进入 stream 前检测重复目标。嵌套 XRefStm 显式遍历，1、2、3 节点循环抛 Circular cross-reference chain。嵌套深度 64 的保护明确抛 PdfReadError，不依赖 RecursionError；65 节点样例验证该错误原因。pypdf 内部可能吞掉的异常仍保存在 `_xref_chain_error`，最终整文档 ValueError 失败。

这一深度策略也不是官方认可的输入上限；未知正式文件兼容性仍需材料验证。

### MEDIUM-3：扫描器 PASS 判定 — 完成

`_structure_errors` 要求 root Count=native 页数、重复引用=0、product 页数=native 页数；另保留物理序列、固定投影、normalize_text 和超限校验。worker 非零或 TIMEOUT 不能聚合成 PASS。`official_total_pages`、`official_data_validation` 均为 UNKNOWN；样本结果独立放在 sample_status。

可选 `--expected-total-pages N` 只表示调用者的预期，不赋予正式来源身份；不一致返回 1。测试覆盖三个独立结构不变量、CLI 预期不符退出 1、真实重复 Page 文件扫描 FAIL。超时只用于扫描工具的子进程，不加到产品检索中。

### MEDIUM-4：重复 Kids — 完成

`_read_pages` 检查每个间接 Page 的 `(idnum,generation)` 唯一性，重复引用原子拒绝。相同 idnum 的非存活 generation 仍由权威对象状态拒绝。正常不同页、多层页树、空白页、null、空数组及空流的原有行为继续验证。

## 测试与实际结果

最终双版本矩阵 Python 均为 **3.12.16**，官方环境为 `/home/dev/venvs/pc-csv/bin/python` + **pypdf 6.19.0**；另以隔离 PYTHONPATH overlay 使用产品现有纯 Python **pypdf 6.21.3** 包及对应 dist-info，没有安装依赖或改共享环境。

- **6.19.0**：最终 PDF 专项 **119 passed**（退出 0，`pdf-619.log`）；PDF/CSV/Pi acceptance **38 passed**（0，`acceptance-619.log`）；相关 CSV/Pi 回归和 PDF doctest **95 passed**（0，`regression-619.log`）；五份扫描退出 **0**（`scan-619.json` / `.log`）。上述 pytest 未失败、未跳过。
- **6.21.3**：最终 PDF 专项 **119 passed**（退出 0，`pdf-621.log`）；acceptance **38 passed**（0，`acceptance-621.log`）；回归和 doctest **95 passed**（0，`regression-621.log`）；扫描退出 **0**（`scan-621.json` / `.log`）。上述 pytest 未失败、未跳过。
- 新测试回放修复前源码及旧扫描器：**29 failed / 77 passed**，退出 **1**（预期基线失败，`baseline-619.log`，命令见 `commands-619.json` 的 baseline 条目）。另一个日志 `baseline-final-619.log` 对应补充最后一个对象号边界测试之前的 **28 failed / 77 passed**，退出 **1**，命令见 `final-commands-619.json`；两者不能互换引用。没有把这些失败归为环境问题。该 106 项集合不含 E2E；最终专项增加 13 项 E2E，共 119 项。此前完整 PDF 基准为 92 项，本次保留并扩展到 119 项。
- Ruff check、Ruff format --check、ty check：分别退出 **0**，覆盖全部 5 个修改的 Python 文件；Windows 初查及工具环境版本另存 `windows-environment.log`；命令和日志在 `quality.json`、`ruff-check.log`、`ruff-format.log`、`ty.log`。
- **Make 未通过**：真实 `make -C competition test-pdf` 退出 **127**，`make: not found`（`make.json` / `.log`）。后续运行的是等价官方 pytest，不冒充 Make PASS。
- 未运行：无关全库、外部模型或服务集成，以及缺少正式输入的隐藏评测。

实际命令、cwd、环境变量、退出码、时限和日志文件详见 `commands-619.json`、`commands-621.json`。旧阶段的 `final-commands-*.json` 及其 pdf-final 日志只保留 118 项阶段证据，不作为最终矩阵。`version-*.log` 保存解释器、包版本、metadata 版本及导入路径。116/118 项阶段日志曾记录测试补充过程；最终结论以当前 119 项 pdf 日志为准。最后增加对象号 token 边界检查后，重新执行了双版本完整矩阵及扫描。

官方等价执行在独立 LF Git archive 的 competition 目录：

```sh
PYTHONPATH=<isolated-src>:<isolated-competition> PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 TZ=UTC /home/dev/venvs/pc-csv/bin/python -m pytest -q -c pytest.ini --confcutdir=. challenges/source-03-pdf-retrieval/acceptance challenges/source-01-table-evidence/acceptance challenges/source-02-pi-history/acceptance
```

6.21.3 只在 PYTHONPATH 最前增加隔离 v621。完整公开 503 页用例包含在上述 acceptance 中。原有 `tests/e2e/test_pdf_roundtrip.py` 的独立 single/collection 数据库重复提交、关闭重开、重开后搜索和 citation.get 回查本轮两版本再次执行；`-s` 日志保存每次提交和回查详情，不把两个分组合并成正式评测结果。

## 五份样本与 41 页差异的独立调查

`scan-619.json` 与 `scan-621.json` 各自记录实际路径、SHA-256、原生 strict 页数、Count、引用数、产品页数、抽取耗时、投影字节数和错误。两版本结果相同：

- 3M：252 页；最大规范化投影 **6867** 字节，物理页 113；超限 0。
- Adobe：99 页；最大 **6729** 字节，页 24；超限 0。
- AES：257 页；最大 **7660** 字节，页 99；超限 0。
- Amazon：81 页；最大 **6541** 字节，页 15；超限 0。
- PepsiCo：503 页；最大 **4951** 字节，页 19；超限 0。

每份 root Count、native 页数、distinct Page 引用数、product 页数完全一致，duplicate=0；合计 **1192**。未发现这些样本的页数差异来自重复页引用或产品枚举。这个结果不能推断正式文件选择，也不能解释题面 **1151** 页，差异 **41** 页仍未解决。没有裁页、改数据或调整统计凑数。

容量通过真实 SourceDefinition 固定 `DOCUMENT_ID\nPAGE_TEXT` 投影与 normalize_text 校验；这里的文档 ID 是样本文件 stem。**normalize_text 扫描不等同于全部样本完整 Memory 入库**。真实 Memory/重启链路证据来自完整公开 PepsiCo acceptance 和产品 E2E；本轮没有重做全部 1192 页的数据库入库，因此不宣称五份都完成本轮全量入库验证。正式 document_id 可能影响容量，需要确认后重扫。

现有官方公开 cases 仅确认 PepsiCo 文件与 5 问；题面固定 revision、1151 页和 24 问不等于公布正式五文件清单。当前材料摘要、哈希和缺失项见 `official-materials.json`；其他四个样本的历史固定 revision SHA 比对记录见 `../review-81fad74a/upstream.json`，本轮未联网重新核验。没有读取 FinanceBench 私有答案或隐藏标注。

## 新增测试入口与 Reviewer 复现

- `tests/test_pdf_structure.py`：`test_hybrid_companion_compressed_page_overrides_classic_free_placeholder`、`test_hybrid_preserves_free_generation_and_newer_revision_authority`、`test_xrefstm_cycles_fail_with_explicit_reason`、`test_prev_exact_offset_does_not_recover_an_old_revision`、`test_hybrid_companion_offset_must_be_exact`、`test_startxref_inside_an_object_number_is_not_an_exact_target`、`test_duplicate_kids_is_rejected_even_when_count_matches`、`test_same_page_number_with_nonlive_generation_is_rejected`、`test_distinct_blank_pages_in_multilevel_tree_keep_order`。
- `tests/test_pdf_pages.py`：`test_full_search_budget_with_hits_bounds_duplicates_and_nonpage_gets`、`test_oversized_search_response_fails_before_get`、`test_candidate_total_overflow_is_explicit`、`test_get_overflow_returns_no_partial_citations`、`test_source_fanout_overflow_is_explicit`、`test_get_cancellation_propagates_without_partial_citations`。
- `tests/test_verify_pdf_pages.py`：结构不变量、预期总页数退出码、真实重复页引用扫描。

本轮隔离测试目录 `/tmp/pc-pdf-r5-kwkkama4`，只由本轮新建。`r5-setup.py.txt`、`r5-runner.py.txt`、`r5-final-setup.py.txt`、`r5-final.py.txt` 保存实际脚本。重新建隔离环境前，先在当前 worktree 生成基线 tar：

```powershell
git -c core.autocrlf=false archive --format=tar --output=work/r5-base.tar c6a5ba8d7af00fae8b38a2e539fa3c333d248ea4 src competition scripts
```

setup 会使用 tempfile 新建目录、复制产品与测试、从基线 archive 提取官方 competition，避免 Windows CRLF 影响冻结 SHA。不要复用其他任务的活动目录。直接扫描可运行：

```sh
PYTHONPATH=src /home/dev/venvs/pc-csv/bin/python scripts/verify_pdf_pages.py --pdf <public.pdf> --output <sample-scan.json> --timeout 180
```

脚本一次扫描一个受限子进程，所有 path 都是实参；没有下载、模型调用或隐藏数据读取。源码哈希、预算和矩阵摘要在 `manifest.json`；证据文件完整清单及哈希在 `artifact-index.json`。建议 Reviewer 重点检查 companion 同 revision 覆盖边界、精确偏移以及预算超限的原子返回行为。

## 外部 BLOCKER 与剩余风险

1. 正式五文件、SHA-256、document_id、数据库/分组映射缺失；1192/1151 差异未解决，需要主办方确认，不能自行判定官方文件损坏或选错。
2. 正式冻结词项数、整页 F1、Evidence Recall、隐藏各组 Recall@20 均未验证；自建/公开 citation 可回查不代表命中正确证据页，也不等于得分。
3. 256 次搜索以及新增工作量/嵌套预算未经官方政策确认，未知长问题或超多来源可能明确失败；应获得规则材料后评估，不能宣称已获认可。
4. 私有 pypdf hooks 仅对 6.19.0/6.21.3 完成当前矩阵。严格对象状态、Count、精确偏移对未知正式 producer 的兼容性尚不可验证，也不宣称覆盖任意损坏图或恶意资源耗尽。
5. 本轮不调整词表、RRF 或候选深度，不新增官方 Recall 成绩。普通合法 classic/stream/hybrid 和五份样本通过，不能替代缺失正式集验证。

建议交由 DeepSeek 独立只读复审当前本地提交。代码与已声明的本地验证已完成；继续保留官方提测 BLOCKED，不推送、不合并、不打 tag、不提测，等待下一步指令。
