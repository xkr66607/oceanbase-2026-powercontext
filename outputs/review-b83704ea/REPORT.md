# PDF 严格对象校验：定向修复与封版审核材料

状态：**LOCAL_FIX_COMPLETE，等待 DeepSeek 定向只读复审**。不代表官方提测 READY。

## Git 基线与范围

- Worktree：`D:\OceanBase-2026\powercontext-pdf`。
- 分支：`competition/source-03-pdf`。
- 基线：`b83704ea60299d40cba14140aa088281487877d1`，开始时 HEAD 一致、工作区干净，`git cat-file -t` 确认对象为 commit。
- 本地保存的 origin 引用：`eaaf9c5d66f9a673581156eab8fb8a163bffaf19`；开始时领先 5 个提交。未 fetch，不将其描述为服务器最新状态。
- 最终提交为独立本地提交，完整 SHA 见聊天交付；也可执行 `git log -1 --format=%H -- outputs/review-b83704ea/REPORT.md` 获取。
- 没有 amend、reset、push、merge、tag、PR 或官方提测。没有修改其他 worktree、官方 acceptance、冻结数据、`pyproject.toml` 或 `uv.lock`。

修改文件：

1. `src/powercontext/sources/pdf_pages.py`：对象偏移前置边界、xref stream Length 的受限引导读取与权威复核；将既有对象头检查提取为供扫描器共用的方法。
2. `scripts/verify_pdf_pages.py`：全部权威 live 直接对象偏移检查、integrity_scope。
3. `tests/test_pdf_structure.py`：新增真实字节级回归及控制样例。
4. `tests/test_verify_pdf_pages.py`：新增引用/未引用坏对象及正常对象扫描测试。
5. `outputs/review-c6a5ba8d/REPORT.md`：明确历史日志与数字、退出码对应关系，固定历史修复提交引用。
6. `outputs/review-c6a5ba8d/artifact-index.json`：仅同步上述报告的 raw/LF 哈希及字节数。
7. `outputs/review-b83704ea/`：本轮命令、日志、报告、扫描、复现脚本及清单。

原有测试没有删除、跳过或弱化。`scope-verification.json` 证明检索、RRF/query planning、classic/hybrid 合并、xref 循环及重复页检查等 9 个相关函数 AST 未变；检索预算、取消行为和既有缓存路径继续由完整 PDF 专项覆盖。没有调整词表、候选深度或排序。

## 四项修复结果

### P0：对象 xref 偏移前置边界 — 完成

位置：`pdf_pages.py::_validate_object_offset`（约 1170 行）、`get_object`（约 1193 行）。

在读取对象头之前，检查 offset 前一字节是 PDF 分隔符或空白。若落在 `17 0 obj` 的 `7` 上，前一字节为 `1`，立即抛明确的 `PdfReadError("Object xref offset is not at a token boundary")`，外层保留 cause 并以 ValueError 原子失败。既有对象号/generation header regex、free/absent/generation 状态检查和已验证缓存命中策略保留。

测试实际构造包含对象 17 的 classic PDF，令对象 7 的 xref 条目指向对象 17 的第二位，并通过第二页 Contents 引用 7。文档被拒绝；正确引用 17 的正常控制可以读取第二页文本。

### P0：xref stream 间接 Length — 完成定向支持与保护

位置：`_xref_stream_length_target`（约 1061 行）、`_bootstrap_xref_length`（约 1092 行）、初始化末尾的权威核验。

- 使用 pypdf 的基础 token/object parser 预读 xref 字典，确定本次 `/Length` 的准确间接引用，不预读完整流。
- 仅当状态尚缺失且请求等于本次 Length 引用时，允许受限标量引导读取。只接受一个无歧义、未压缩、非负整数对象，值不得超过文档字节数。
- 引导值保存在单独待核验表，不写入普通对象缓存、不伪造 live 状态，不开放任意缺失对象读取。
- xref 链加载后，重新经过普通严格 get_object；必须通过 free/absent/generation/header 检查，并且权威 offset 和整数值与引导结果一致，否则整文档拒绝。
- 本次 Length 读取窗口在成功与失败路径都恢复；普通 Contents 等引用继续使用原有校验。

真实 xref stream 样例 `/Length 8 0 R` 的有效整数读取成功；缺失、null、字符串、自引用、负值、错误长度，以及 xref free、错误 offset、generation 不匹配均拒绝；另验证普通缺失 Contents 没有因此获得放行。

支持范围明确受限：本轮验证的是单一无歧义、未压缩整数对象。间接引用链、压缩 Length 或多个同号候选不会通过该引导路径；歧义时拒绝，不猜测 revision。此结论不等于覆盖所有可能的 PDF producer/间接 Length 布局。

### P1：扫描器对象偏移完整性 — 完成

扫描器创建同一产品严格 reader，对 `_page_object_states` 中所有 kind=1 的权威 live 直接对象调用同一个 `_validate_object_offset`，不单独复制一套宽松规则。不只检查被页树、字体或正文实际访问的对象。

`integrity_scope` 明确 PASS 覆盖：权威 live 直接对象的 token 边界/对象号/generation，严格页面解析/Count/唯一引用/顺序，固定投影及 normalize_text 容量。该范围不等于全 PDF 语义校验，也不代表官方质量验证。聚合输出保留 `official_total_pages="UNKNOWN"`、`official_data_validation="UNKNOWN"`。

扫描测试分别令损坏对象 7 被页面引用或不被引用，两种情况都 FAIL；正常对象 PASS，并记录真实校验对象数量。这样未使用的尾部偏移损坏也不能误报 PASS。

### P2：历史报告日志引用 — 完成事实校正

实际核对与请求中的描述不同：

- `outputs/review-c6a5ba8d/baseline-619.log`：**29 failed / 77 passed**，退出 **1**；对应 `commands-619.json` 的 baseline 条目。
- `outputs/review-c6a5ba8d/baseline-final-619.log`：**28 failed / 77 passed**，退出 **1**；对应 `final-commands-619.json`。

因此没有把 29 错改为引用只有 28 的日志。报告现明确列出两份文件、数字和退出码，禁止互换；两份原始日志均未改动，`scope-verification.json` 保存与基线 Git blob 一致性证据。报告历史提交固定为 b83704ea，避免本轮文档修正使“最近修改报告的提交”被误当作旧测试提交。报告索引哈希同步更新。

## Python 3.12 双版本：本轮真实结果

所有下列测试都在本轮新建 `/tmp/pc-pdf-final-nizw_ly2` 中执行，没有借用历史 PASS。Python **3.12.16**；主解释器 `/home/dev/venvs/pc-csv/bin/python`，依赖 pypdf **6.19.0**。6.21.3 通过本轮隔离目录中的现有纯 Python 包及匹配 dist-info overlay，版本、metadata 和实际 import 路径见 `version-*.log`。未安装依赖或改共享环境。

**pypdf 6.19.0**：

- PDF 专项（结构、页面、扫描器、真实入库/重复提交/重启/检索/citation 回查）：**134 passed**，退出 **0**，`pdf-619.log`。
- 官方 PDF/CSV/Pi acceptance（含公开完整 PepsiCo 503 页用例）：**38 passed**，退出 **0**，`acceptance-619.log`。
- 相关 CSV/Pi 回归与 PDF doctest：**95 passed**，退出 **0**，`regression-619.log`。
- Ruff check、格式检查：均 **0**，`ruff-check-619.log`、`ruff-format-619.log`。
- 类型检查最终 **0**，`ty-final-619.log`。
- 五份公开 PDF 样本扫描：退出 **0**，`scan-619.json` / `.log`。

**pypdf 6.21.3**：

- PDF 专项 **134 passed**，退出 **0**，`pdf-621.log`。
- acceptance **38 passed**，退出 **0**，`acceptance-621.log`。
- 回归与 doctest **95 passed**，退出 **0**，`regression-621.log`。
- Ruff check、格式检查均 **0**，`ruff-check-621.log`、`ruff-format-621.log`。
- 类型检查最终 **0**，`ty-final-621.log`；命令显式增加 v621 搜索路径。
- 五份样本扫描退出 **0**，`scan-621.json` / `.log`。

上述 pytest 最终没有 failed/skipped。历史 PDF 基准 119 项完整保留，本轮新增 15 个参数化用例，共 134 项。独立结构+扫描集合 62 项在两版都包含于该专项中。

Ruff **0.15.20**、ty **0.0.56** 使用已有原生可执行文件，未安装新包。ty 显式指定 Python 3.12 解释器及目标版本。初次两版 ty 均退出 **2**：隔离副本缺少 pyproject 中已有的 integration 搜索目录。将当前 worktree 对应目录复制到本轮临时目录后重跑，退出 **0**；未修改配置、规则或产品源码。初次失败原始 `ty-*.log` 保留，最终命令见 `ty-final-commands.json`，补齐内容见 `ty-environment-repair.json`。

**Make 没有通过**：两版实际 `/bin/sh -c 'make -C competition test-pdf'` 均退出 **127**，`make: not found`，见 `make-*.log`。通过的是使用官方配置及固定数据的等价 pytest 命令，不把它称作 Make PASS。

基线回放：用 b83704ea 原始源码及扫描器，运行当前结构+扫描测试，两版均 **14 failed / 48 passed**，退出 **1**，见 `baseline-*.log`。这是预期复现失败；失败也包含新增错误原因/metadata 断言，不能把 14 个失败都称为 14 个独立代码漏洞。没有将基线日志作为修复后 PASS。

未运行：无关全库、外部模型/服务、未知正式五文件和隐藏评测。未运行官方 F1/Evidence Recall/隐藏 Recall@20。

## 实际命令与复现

`commands-619.json`、`commands-621.json` 保存每条完整 argv、cwd、环境变量、退出码、耗时、时限和日志名；类型检查最终命令单列于 `ty-final-commands.json`。

PDF 专项，在隔离目录根执行：

```sh
PYTHONPATH=<src>:<competition> PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 /home/dev/venvs/pc-csv/bin/python -m pytest -q -s tests/test_pdf_structure.py tests/test_pdf_pages.py tests/test_verify_pdf_pages.py tests/e2e/test_pdf_roundtrip.py tests/e2e/test_pdf_pages_evidence.py
```

官方等价命令，在该副本的 competition 目录执行：

```sh
PYTHONPATH=<src>:<competition> PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 TZ=UTC /home/dev/venvs/pc-csv/bin/python -m pytest -q -c pytest.ini --confcutdir=. challenges/source-03-pdf-retrieval/acceptance challenges/source-01-table-evidence/acceptance challenges/source-02-pi-history/acceptance
```

回归入口为 `tests/test_csv_rows.py`、`tests/test_pi_session.py`、`tests/e2e/test_csv_row_persistence.py`、`tests/e2e/test_pi_session_capture.py`，加 `--doctest-modules src/powercontext/sources/pdf_pages.py`。6.21.3 在 PYTHONPATH 最前增加 v621。

Ruff 对四个修改的 Python 文件执行 `check --no-cache --no-fix`、`format --no-cache --check`。ty 使用 `check --python /home/dev/venvs/pc-csv/bin/python --python-version 3.12`，6.21.3 另加 `--extra-search-path <v621>`；没有忽略规则或压制失败。

扫描：

```sh
PYTHONPATH=<src>:<competition> /home/dev/venvs/pc-csv/bin/python scripts/verify_pdf_pages.py --pdf <public-pdf-paths> --output <sample-scan.json> --timeout 180
```

扫描单 PDF worker 最长 180 秒，整批 harness 最长 600 秒；产品解析/检索没有新增内部墙钟超时。三个 `pdf-final-*.py.txt` 文件保存本轮实际 setup、runner 和 ty 环境补齐脚本。setup 以 tempfile 创建新目录；从以下 archive 提取 LF 官方文件，避免更改工作区冻结数据：

```powershell
git -c core.autocrlf=false archive --format=tar --output=work/pdf-final-base.tar b83704ea60299d40cba14140aa088281487877d1 src competition scripts
```

重新执行 setup 时只创建新的隔离目录，不覆盖其他活动 worktree。交付文件 SHA 和内容清单见 `manifest.json`、`artifact-index.json`；raw 与 LF 规范化哈希同时保存，避免 Git CRLF checkout 差异造成误判。

## 新增测试名称

`tests/test_pdf_structure.py`：

- `test_object_xref_offset_inside_17_cannot_impersonate_7`。
- `test_xref_stream_indirect_length_reads_a_valid_integer`。
- `test_xref_stream_indirect_length_missing_or_noninteger_is_rejected`（5 种）。
- `test_bootstrap_length_is_checked_against_authoritative_xref`（free、offset、generation 三种）。
- `test_xref_stream_indirect_length_with_wrong_value_is_rejected`。
- `test_length_bootstrap_does_not_allow_other_absent_objects`。

`tests/test_verify_pdf_pages.py`：

- `test_scan_rejects_object_number_tail_offsets`（被引用与未被引用两种）。
- `test_scan_accepts_normal_object_offsets_with_explicit_scope`。

## 样本扫描与剩余外部风险

两版各自结果一致，全部 PASS，共校验 **5061 个**权威 live 直接对象偏移：

- 3M：252 页，1990 个直接对象偏移；最大规范化投影 6867 字节，页 113，超限 0。
- Adobe：99 页，341 个偏移；最大 6729 字节，页 24，超限 0。
- AES：257 页，1132 个偏移；最大 7660 字节，页 99，超限 0。
- Amazon：81 页，391 个偏移；最大 6541 字节，页 15，超限 0。
- PepsiCo：503 页，1207 个偏移；最大 4951 字节，页 19，超限 0。

每份 native 页数、根 Count、唯一 Page 引用数、product 页数一致，无重复引用。扫描使用真实 SourceDefinition 的 `DOCUMENT_ID\nPAGE_TEXT` 与 normalize_text；document_id 为样本 stem。容量扫描不冒充全部 1192 页的真实 Memory 入库；真实存储/重启证据来自公开完整 PepsiCo acceptance 及分开的产品 E2E 数据库。

仍需外部确认：正式五文件及 SHA、document_id、数据库分组映射，官方 **1151** 与样本 **1192** 的 **41 页差异**；官方冻结词项数、F1、Evidence Recall 与隐藏组 Recall@20；256 次搜索及现有其他预算策略是否被官方认可。仅 PepsiCo 在公开 cases 中被确认属于正式公开部分。没有新增网络请求、私有答案或隐藏证据读取，也没有修改页数凑数。

私有 pypdf hooks 的兼容性证据限于 6.19.0/6.21.3 和本轮样本；受限 Length 引导读取的适用范围如上。不声称任意损坏图、任意 producer 或正式未知集已经通过。

四项任务的代码与声明范围内本地验证完成。建议 DeepSeek 只读检查对象边界、Length 临时读取窗口及权威复核、扫描 PASS scope、历史日志对应关系。完成本地独立提交后停止；不主动开启下一轮修复，不推送、合并、打 tag 或官方提测。
