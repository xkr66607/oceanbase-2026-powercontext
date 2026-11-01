# 最终验证命令与实际退出码

Python3.12.16；6.21.3通过测试专用纯Python包overlay加载自本地已有安装，未改生产依赖。所有最终命令的源码SHA均为 `4bd7b6b30e5b11c0e21435ecabd1e44d1be1699ba71579a4291f2c56e237c3ce`。

## verified-suite

exit 0，184.200s，pypdf 6.19.0；日志 `verified-suite.log`。

```bash
/home/dev/venvs/pc-csv/bin/python -m pytest -q tests/test_pdf_pages.py tests/test_pdf_structure.py tests/test_verify_pdf_pages.py tests/test_pdf_query_edges.py tests/test_pdf_final_closure.py tests/test_pdf_page_tree_indirection.py tests/test_pdf_section_headings.py tests/test_pdf_header_syntax.py tests/e2e/test_pdf_roundtrip.py tests/e2e/test_pdf_pages_evidence.py tests/e2e/test_pdf_retrieval_quality.py tests/e2e/test_pdf_query_edges_runtime.py tests/e2e/test_pdf_final_closure_runtime.py tests/e2e/test_pdf_indirect_page_tree_roundtrip.py tests/e2e/test_pdf_section_evidence.py tests/e2e/test_pdf_semantic_evidence.py -rs tests/builtin/artifacts/memory tests/builtin/persistence/test_memory.py tests/builtin/runtime/test_scope_cache.py tests/e2e/test_builtin_runtime.py tests/e2e/test_memory_search_concurrency.py tests/test_csv_rows.py tests/test_pi_session.py tests/e2e/test_csv_row_persistence.py tests/e2e/test_pi_session_capture.py --doctest-modules src/powercontext/sources/pdf_pages.py
```

## verified-suite-621

exit 0，188.736s，pypdf 6.21.3；日志 `verified-suite-621.log`。

```bash
/home/dev/venvs/pc-csv/bin/python -m pytest -q tests/test_pdf_pages.py tests/test_pdf_structure.py tests/test_verify_pdf_pages.py tests/test_pdf_query_edges.py tests/test_pdf_final_closure.py tests/test_pdf_page_tree_indirection.py tests/test_pdf_section_headings.py tests/test_pdf_header_syntax.py tests/e2e/test_pdf_roundtrip.py tests/e2e/test_pdf_pages_evidence.py tests/e2e/test_pdf_retrieval_quality.py tests/e2e/test_pdf_query_edges_runtime.py tests/e2e/test_pdf_final_closure_runtime.py tests/e2e/test_pdf_indirect_page_tree_roundtrip.py tests/e2e/test_pdf_section_evidence.py tests/e2e/test_pdf_semantic_evidence.py -rs tests/builtin/artifacts/memory tests/builtin/persistence/test_memory.py tests/builtin/runtime/test_scope_cache.py tests/e2e/test_builtin_runtime.py tests/e2e/test_memory_search_concurrency.py tests/test_csv_rows.py tests/test_pi_session.py tests/e2e/test_csv_row_persistence.py tests/e2e/test_pi_session_capture.py --doctest-modules src/powercontext/sources/pdf_pages.py
```

## acceptance-verified

exit 0，51.451s，pypdf 6.19.0；日志 `acceptance-verified.log`。

```bash
/home/dev/venvs/pc-csv/bin/python -m pytest -q -s -c competition/pytest.ini --confcutdir=competition competition/challenges/source-01-table-evidence/acceptance work/pdf-page-tree-compat/lf-checkout/competition/challenges/source-02-pi-history/acceptance competition/challenges/source-03-pdf-retrieval/acceptance
```

## acceptance-verified-621

exit 0，59.659s，pypdf 6.21.3；日志 `acceptance-verified-621.log`。

```bash
/home/dev/venvs/pc-csv/bin/python -m pytest -q -s -c competition/pytest.ini --confcutdir=competition competition/challenges/source-01-table-evidence/acceptance work/pdf-page-tree-compat/lf-checkout/competition/challenges/source-02-pi-history/acceptance competition/challenges/source-03-pdf-retrieval/acceptance
```

## verified-81-old27

exit 0，87.888s，pypdf 6.19.0；日志 `verified-81-old27.log`。

```bash
/home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-semantic-repair/quality81.py verified old27
```

## verified-81-holdout

exit 0，43.342s，pypdf 6.19.0；日志 `verified-81-holdout.log`。

```bash
/home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-semantic-repair/quality81.py verified holdout
```

## verified-81-positions

exit 0，17.509s，pypdf 6.19.0；日志 `verified-81-positions.log`。

```bash
/home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-semantic-repair/quality81.py verified positions
```

## financial-verified

exit 0，95.638s，pypdf 6.19.0；日志 `financial-verified.log`。

```bash
/home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-semantic-repair/financial.py verified
```

## public503-verified

exit 0，50.737s，pypdf 6.19.0；日志 `public503-verified.log`。

```bash
/home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-semantic-repair/public503.py public503-verified.json
```

## ruff

exit 0，0.130s；`final-ruff.log`。

```bash
/home/dev/venvs/powercontext-dev/bin/ruff check --no-cache --no-fix src/powercontext/sources/pdf_pages.py tests/test_pdf_header_syntax.py tests/e2e/test_pdf_semantic_evidence.py
```

## format

exit 0，0.090s；`final-format.log`。

```bash
/home/dev/venvs/powercontext-dev/bin/ruff format --no-cache --check src/powercontext/sources/pdf_pages.py tests/test_pdf_header_syntax.py tests/e2e/test_pdf_semantic_evidence.py
```

## ty

exit 0，1.703s；`final-ty.log`。

```bash
/home/dev/venvs/powercontext-dev/bin/ty check --python /home/dev/venvs/pc-csv/bin/python --python-version 3.12 src/powercontext/sources/pdf_pages.py tests/test_pdf_header_syntax.py tests/e2e/test_pdf_semantic_evidence.py
```

## 不混为最终通过的记录

- before-semantic：12 failed，before-headers：3 failed，均是在实际C5源码上执行的修复前证据。后来追加3个反向格式及1个小数负例，不声称它们也在原始12例中。
- before-decimal exit4是pytest选择器输入错误、没有运行测试；before-decimal-selected exit1才是金额误召回的实际失败证据，decimal-fixed exit0。
- 初次静态检查曾报C901，已通过提取纯字面值模式辅助函数解决，没有忽略规则或降低阈值；最终Ruff/format/ty全部exit0。
- final/release开头的历史阶段日志保留，不代替 verified 最终字节版本。paired-timing-final是最后纯函数提取前的同库配对测量，不声称为最终构建SLA。
- 16项skip为缺少专用OceanBase测试库，均未新增skip。
- acceptance使用官方等价pytest命令。Pi路径为已有精确Git LF镜像，原冻结文件未改。没有将其写成Make命令PASS。
