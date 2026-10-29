# PDF 契约审计与修复证据

审计基线：eaaf9c5d66f9a673581156eab8fb8a163bffaf19；分支 competition/source-03-pdf；开始时工作区干净。

## 判定口径

PASS 仅表示列出的静态检查或实际本地测试通过，不代表官方隐藏验收通过。FAIL 表示已复现问题；未验证不得推断通过。本轮不读取隐藏资产、答案和证据标注，不调整检索参数，不修改官方 acceptance 或冻结数据。

## 接口与契约逐项检查表

- PASS：模块导入、PDFDocumentInput 的 document_id/content，以及 PDFPageInput 的 document_id/document_sha256/page_number/text 字段和类型。源码 pdf_pages.py 的公开模型；tests/test_pdf_pages.py 实际调用。
- PASS：parse_pdf_document 返回 tuple[PDFPageInput, ...]；search_pdf_pages 保留 question、limit=10 及 tuple citation 返回；公开导出保留。源码公开函数及 __all__；PDF 单元/E2E 与公开 acceptance。
- PASS：Definition name=pdf-page、version=1、input_class=PDFPageInput；CAPTURED、read 回读；test_the_definition_describes_the_page_source、test_a_captured_page_exposes_its_document_identity_and_text。
- PASS：身份由 document_id、完整 SHA-256、物理页码确定；分隔符转义、长 ID 摘要、256字符上限。pdf_page_source_id、_identity_digest 及相应身份测试。
- PASS：投影 content 为 DOCUMENT_ID\nPAGE_TEXT，metadata 恰含三个规定字段。PDFPageTextEvidenceProjection；test_the_text_evidence_projection_matches_the_page_contract。
- PASS：全部物理页按序、1起始、空白页保留、完整原文件摘要；test_every_physical_page_is_kept_in_document_order 等。
- PASS：合法空密码权限、真实密码拒绝、空文件/非PDF/截断输入 ValueError；现有 PDF 单元和公开构造测试。
- FAIL → 已修复并回归 PASS：后续页 /Contents 引用不存在对象时，pypdf 返回空正文而不抛错，产品错误地成功返回部分正文。_validate_page_contents 校验引用必须解析为流或流数组，合法缺省/null/空数组仍允许；异常统一由原有页级路径转为 ValueError。test_a_missing_later_page_stream_fails_atomically_and_valid_retry_succeeds 验证损坏第二页原子失败、有效原文重试成功。
- PASS：正文较长时 parse 不截断、不跨页混入；test_long_page_text_and_table_numbers_are_not_truncated_or_moved，重复数字逐项计数。
- PASS（构造样例）：两列数字、空白页、两个修订在真实链路中保持页身份及文字；tests/e2e/test_pdf_roundtrip.py。
- PASS（构造样例）：显式 WinAnsi 字体编码的重音字符、括号、小数和千分位保留；test_extractable_accented_text_and_punctuation_are_preserved。未验证真实复杂财报所有布局、字体/编码的完整覆盖。构造两列不能代表所有多栏布局；不据此更换 plain 模式。
- PASS：PDF bytes → parse → Source → SQLite Runtime → Memory → 关闭 → 重开 → search → MemoryCitation → memory.get。test_pdf_bytes_revisions_and_blank_pages_survive_duplicate_capture_and_restart；全部四页（含两个空白页）处理计数、四个持久化 Source、两份修订正文、旧 citation 及精确 metadata 均断言。
- PASS：重复 observation 幂等、scope 隔离、limit、不同页面、混合 Source 过滤。tests/e2e/test_pdf_pages_evidence.py。
- PASS：pipeline 临时失败后关闭重开，重新 flush 能处理全部未完成页面并返回真实 citation；test_failed_extraction_can_be_retried_after_restart_without_losing_pages。
- FAIL（剩余容量风险）：合成页解析得到13000 UTF-8字节，通过与官方相同的一页一条 pipeline 入库，flush 抛 InvalidMemoryCandidateError：memory entry text must not exceed 8192 UTF-8 bytes。涉及 builtin/artifacts/memory/canonical.py normalize_text；不是解析截断。官方是否含触发页未知。未修改原生 Memory 公共行为，未通过截断、改变投影或伪造引用绕过限制。
- 未验证：官方冻结词项数90%～110%、证据词项召回0.95、标注整页F1 0.95、各组 evidence-page Recall@20≥0.70。没有相关参考资产，公开 acceptance 不检查正确目标页召回。
- PASS（修改范围检查）：只修改 PDF 模块及产品测试；Runtime/Memory 公共行为、CSV/Pi 源码、官方 acceptance/评分和冻结数据未修改。
- 未验证：远端推送状态、平台填写 SHA/分支匹配、官方得分。本轮按要求不推送、不提测。

## 实际执行与环境限制

环境：Windows Python 3.13.3 / pypdf 6.21.3；官方要求 Linux Python 3.12 / pypdf 6.19.0。当前 worktree 不具备 competition/.venv，现有 Windows 环境无 pytest_asyncio。

- 原始 PDF 产品测试：34 passed。
- 最终 PDF 专项：43 passed；包含新增真实 E2E 和重音字符样例。
- CSV/Pi 产品专项：93 passed。PDF 模块 doctest：2 passed。
- Ruff check --no-fix、Ruff format --check、ty check 三个修改的 Python 文件：PASS；git diff --check：PASS。
- make -C competition test-pdf：已尝试，环境阻塞，未完成官方锁定命令。
- 原样 acceptance 的 Windows 兼容执行：37 passed、1 failed；覆盖 PDF、CSV、Pi。通过 work/async_support.py 驱动原始 async 测试，未改测试断言和输入；这是兼容执行，不是官方环境通过。
- Pi 唯一失败位于测试输入 SHA 校验，进入产品解析前失败：converted-pi.jsonl 当前 CRLF 摘要 6cfeb3a3ecd1b84a27966d9ae9479439d8893d0c66956e6f00d0ee94723100e8；内存中仅将 CRLF 转为 LF，摘要为清单规定的381ed5d1e98494ae33bae23c6d8dade8487182a2734c60aa325b9cbbd1f629a5。git ls-files --eol 确认 i/lf、w/crlf。未改冻结文件，也不将失败记为通过。
- 完整产品 tests（pytest -q tests --maxfail=15）：已实际启动，44%处曾连续数分钟无新输出，停止自身 pytest 进程时日志已推进至约45%；没有完整汇总，剩余测试未验证，不记为通过。已出现的两项失败按收集顺序定位后独立重跑确认：tests/client/test_receiver_service.py 的 test_systemd_user_service_is_secret_free_target_scoped_and_reversible 和 test_systemd_user_service_uses_the_invoked_venv_entrypoint_when_it_is_not_on_path，均为生成的 systemd unit 文本不包含预期原始 Windows 路径字符串。它们不经过 PDF 模块，本轮不扩大修改服务代码。完整套件包含源文件修改期间的运行，最终修改另由43项 PDF 专项验证。
- 未运行依赖模型、外部数据库/服务的 opt-in 测试；没有安装依赖或联网。
- 公开构造边界用例最终独立兼容执行：5 passed，完整报告用例单独排除（此前组合运行已执行并通过该用例）。环境警告 asyncio_mode 未识别仍保留。

## 修复边界和审核结论

本轮修复一个可复现的原子失败契约缺陷。该缺陷能导致本题失败，但没有证据证明它就是官方零分根因。检索词表、RRF、年份角色和抽取模式全部保持不变；避免依据公开问题调参。

容量限制是另一个已复现风险：固定整页投影和固定 pipeline 与原生 Memory 上限存在兼容边界。解决它需要先明确如何在保留完整正文、页级身份和原生公共行为的条件下承载长页；本轮没有用不符合契约的捷径掩盖问题。

本地提交仅代表可审核的有限修复，不构成获得50分的证明。应先由只读 Reviewer 核查引用校验是否误拒合法 PDF、各项未验证是否如实保留，再决定推送和下一轮容量方案。

## 复现命令

在当前 worktree，设置 PYTHONPATH=src 后执行：

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_pdf_pages.py tests/e2e/test_pdf_pages_evidence.py tests/e2e/test_pdf_roundtrip.py
.\.venv\Scripts\python.exe -m pytest -q tests/test_csv_rows.py tests/test_pi_session.py tests/e2e/test_csv_row_persistence.py tests/e2e/test_pi_session_capture.py
.\.venv\Scripts\python.exe -m pytest -q --doctest-modules src/powercontext/sources/pdf_pages.py
.\.venv\Scripts\ruff.exe check --no-fix src/powercontext/sources/pdf_pages.py tests/test_pdf_pages.py tests/e2e/test_pdf_roundtrip.py
.\.venv\Scripts\ruff.exe format --check src/powercontext/sources/pdf_pages.py tests/test_pdf_pages.py tests/e2e/test_pdf_roundtrip.py
.\.venv\Scripts\ty.exe check src/powercontext/sources/pdf_pages.py tests/test_pdf_pages.py tests/e2e/test_pdf_roundtrip.py
```

公开兼容执行命令（PYTHONPATH 另包含 competition、work；async_support 仅桥接 asyncio.run，不进入产品提交）：

```powershell
.\.venv\Scripts\python.exe -m pytest -q -c competition/pytest.ini -o addopts='' -p async_support --confcutdir=competition competition/challenges/source-03-pdf-retrieval/acceptance competition/challenges/source-01-table-evidence/acceptance competition/challenges/source-02-pi-history/acceptance
```
