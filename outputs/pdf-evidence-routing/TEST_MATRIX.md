# 本轮实际测试记录

最终生产源码 SHA-256：`58a244672682c500f59a7187b70d7af9f695ef680746ffeac82db80fe9ca8a45`。Python 3.12.16，pypdf 6.19.0。

命令在 WSL 内运行；JSON 保存 cwd、环境、实际命令、源码 SHA 和退出码。`run.py` 自身可能以 0 退出，必须读取其中的子进程 exit_code。基线回归的 exit 1 是修复前缺陷证据，不能算最终测试失败。

## baseline-sections-final

exit `1`；耗时 `37.030s`；原始日志 [baseline-sections-final.log](baseline-sections-final.log)。

```bash
/home/dev/venvs/pc-csv/bin/python -m pytest -q tests/e2e/test_pdf_section_evidence.py
```

## sections-final

exit `0`；耗时 `29.851s`；原始日志 [sections-final.log](sections-final.log)。

```bash
/home/dev/venvs/pc-csv/bin/python -m pytest -q tests/e2e/test_pdf_section_evidence.py tests/test_pdf_section_headings.py
```

## pdf-final

exit `0`；耗时 `155.833s`；原始日志 [pdf-final.log](pdf-final.log)。

```bash
/home/dev/venvs/pc-csv/bin/python -m pytest -q tests/test_pdf_pages.py tests/test_pdf_structure.py tests/test_verify_pdf_pages.py tests/test_pdf_query_edges.py tests/test_pdf_final_closure.py tests/test_pdf_page_tree_indirection.py tests/test_pdf_section_headings.py tests/e2e/test_pdf_roundtrip.py tests/e2e/test_pdf_pages_evidence.py tests/e2e/test_pdf_retrieval_quality.py tests/e2e/test_pdf_query_edges_runtime.py tests/e2e/test_pdf_final_closure_runtime.py tests/e2e/test_pdf_indirect_page_tree_roundtrip.py tests/e2e/test_pdf_section_evidence.py
```

## acceptance-final

exit `0`；耗时 `59.921s`；原始日志 [acceptance-final.log](acceptance-final.log)。

```bash
/home/dev/venvs/pc-csv/bin/python -m pytest -q -s -c competition/pytest.ini --confcutdir=competition competition/challenges/source-01-table-evidence/acceptance work/pdf-page-tree-compat/lf-checkout/competition/challenges/source-02-pi-history/acceptance competition/challenges/source-03-pdf-retrieval/acceptance
```

## related-final

exit `0`；耗时 `54.232s`；原始日志 [related-final.log](related-final.log)。

```bash
/home/dev/venvs/pc-csv/bin/python -m pytest -q -rs tests/builtin/artifacts/memory tests/builtin/persistence/test_memory.py tests/builtin/runtime/test_scope_cache.py tests/e2e/test_builtin_runtime.py tests/e2e/test_memory_search_concurrency.py tests/test_csv_rows.py tests/test_pi_session.py tests/e2e/test_csv_row_persistence.py tests/e2e/test_pi_session_capture.py --doctest-modules src/powercontext/sources/pdf_pages.py
```

## public503-final

exit `0`；耗时 `74.338s`；原始日志 [public503-final.log](public503-final.log)。

```bash
/home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-evidence-routing/public503.py public503-final.json
```

## trace-final

exit `0`；耗时 `33.987s`；原始日志 [trace-final.log](trace-final.log)。

```bash
/home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-evidence-routing/trace_public.py final
```

## final-81-old27

exit `0`；耗时 `90.626s`；原始日志 [final-81-old27.log](final-81-old27.log)。

```bash
/home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-evidence-routing/quality81.py final old27
```

## final-81-holdout

exit `0`；耗时 `51.652s`；原始日志 [final-81-holdout.log](final-81-holdout.log)。

```bash
/home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-evidence-routing/quality81.py final holdout
```

## final-81-positions

exit `0`；耗时 `18.415s`；原始日志 [final-81-positions.log](final-81-positions.log)。

```bash
/home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-evidence-routing/quality81.py final positions
```

## compare81-final

exit `0`；耗时 `55.224s`；原始日志 [compare81-final.log](compare81-final.log)。

```bash
/home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-evidence-routing/compare81.py
```

## financial-final

exit `0`；耗时 `101.090s`；原始日志 [financial-final.log](financial-final.log)。

```bash
/home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-evidence-routing/financial.py final
```

## paired-final

exit `0`；耗时 `182.519s`；原始日志 [paired-final.log](paired-final.log)。

```bash
/home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-evidence-routing/paired.py
```

## make-pdf-final

exit `1`；耗时 `0.167s`；原始日志 [make-pdf-final.log](make-pdf-final.log)。

```bash
make -C competition PYTHON=/home/dev/venvs/pc-csv/bin/python test-pdf
```

## ruff

exit `0`；耗时 `0.151s`；日志 `final-ruff.log`。

```bash
/home/dev/venvs/powercontext-dev/bin/ruff check --no-cache --no-fix src/powercontext/sources/pdf_pages.py tests/test_pdf_section_headings.py tests/e2e/test_pdf_section_evidence.py
```

## format

exit `0`；耗时 `0.092s`；日志 `final-format.log`。

```bash
/home/dev/venvs/powercontext-dev/bin/ruff format --no-cache --check src/powercontext/sources/pdf_pages.py tests/test_pdf_section_headings.py tests/e2e/test_pdf_section_evidence.py
```

## ty

exit `0`；耗时 `1.669s`；日志 `final-ty.log`。

```bash
/home/dev/venvs/powercontext-dev/bin/ty check --python /home/dev/venvs/pc-csv/bin/python --python-version 3.12 src/powercontext/sources/pdf_pages.py tests/test_pdf_section_headings.py tests/e2e/test_pdf_section_evidence.py
```

## 结果与环境边界

- 最终 PDF 专项：289 passed，包含原276项及新增13项。
- CSV/Pi/PDF acceptance：38 passed。Pi 使用既有 exact Git LF 镜像，原冻结文件没有改写。
- 相关 Memory/Runtime/CSV/Pi 与 PDF doctest：175 passed，16 skipped。16项需要专用 OceanBase 测试库，本轮 NOT VERIFIED，没有新增 skip。
- 503页公开 PDF：503页完整解析与入库；全部503页重复提交不产生新版本；两次重开各503页，1006次整页精确回查。
- Windows 原样 make 命令 exit 1（make-windows.log）；WSL 的 Make 启动尝试也失败，make 进程未启动，Python launcher exit 1。没有安装依赖。通过的是上列等价官方 pytest acceptance 命令，不能写为 Make PASS。
- Ruff、format、ty 检查范围为本轮3个生产/测试文件；没有宣称全仓静态检查。
- pypdf 6.21.3 本轮未重新执行矩阵；不得将旧报告的双版本结果当成本轮证据。
