# 实际测试矩阵

本轮主环境：Python3.12.16 / pypdf6.19.0；既有powercontext-dev环境用于Ruff/ty和HTTP容量测试，未安装依赖。

完整PDF276通过（含此前246及新增30）；三题组合公开验收38通过，其中Pi公开资产使用从同一HEAD导出的原始LF字节隔离副本。Memory/Runtime80通过/16环境跳过，HTTP容量4通过，CSV/Pi产品回归及doctest95通过。503页全链路和五样本扫描通过。

主测试cwd为 `/mnt/d/OceanBase-2026/powercontext-pdf`，PYTHONPATH、完整argv和实际源码SHA保存在各command.json。主调用入口：

```powershell
wsl -e /home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-page-tree-compat/run.py <new-log-name> -m pytest <arguments>
```

复跑用新的日志名和phase，不覆盖原始证据。以下包含真实基线失败；baseline-indirection有8个合法输入失败，另外12项是损坏控制的错误原因被提前拒绝遮蔽，不解释为20个独立缺陷。

## acceptance-all-with-pi-lf-command.json

exit=0；驱动秒数=52.370；38 passed in 51.12s

`/home/dev/venvs/pc-csv/bin/python -m pytest -q -s -c competition/pytest.ini --confcutdir=competition competition/challenges/source-01-table-evidence/acceptance work/pdf-page-tree-compat/lf-checkout/competition/challenges/source-02-pi-history/acceptance competition/challenges/source-03-pdf-retrieval/acceptance`

## baseline-indirection-command.json

exit=1；驱动秒数=14.678；20 failed, 8 passed in 13.60s

`/home/dev/venvs/pc-csv/bin/python -m pytest -q tests/test_pdf_page_tree_indirection.py`

## csv-pi-regression-command.json

exit=0；驱动秒数=25.639；95 passed in 24.42s

`/home/dev/venvs/pc-csv/bin/python -m pytest -q tests/test_csv_rows.py tests/test_pi_session.py tests/e2e/test_csv_row_persistence.py tests/e2e/test_pi_session_capture.py --doctest-modules src/powercontext/sources/pdf_pages.py`

## indirect-runtime-command.json

exit=0；驱动秒数=11.165；2 passed in 10.23s

`/home/dev/venvs/pc-csv/bin/python -m pytest -q tests/e2e/test_pdf_indirect_page_tree_roundtrip.py`

## indirect-runtime-final-command.json

exit=0；驱动秒数=14.608；2 passed in 13.11s

`/home/dev/venvs/pc-csv/bin/python -m pytest -q tests/e2e/test_pdf_indirect_page_tree_roundtrip.py`

## indirection-fixed-command.json

exit=0；驱动秒数=13.733；112 passed in 12.80s

`/home/dev/venvs/pc-csv/bin/python -m pytest -q tests/test_pdf_page_tree_indirection.py tests/test_pdf_structure.py tests/test_pdf_final_closure.py`

## memory-capacity-command.json

exit=0；驱动秒数=24.540；4 passed in 20.07s

`/home/dev/venvs/powercontext-dev/bin/python -m pytest -q tests/e2e/test_memory_capacity.py`

## memory-runtime-command.json

exit=0；驱动秒数=30.069；80 passed, 16 skipped in 28.36s

`/home/dev/venvs/pc-csv/bin/python -m pytest -q -rs tests/builtin/artifacts/memory tests/builtin/persistence/test_memory.py tests/builtin/runtime/test_scope_cache.py tests/e2e/test_builtin_runtime.py tests/e2e/test_memory_search_concurrency.py`

## pdf-full-command.json

exit=0；驱动秒数=115.385；276 passed in 114.00s (0:01:54)

`/home/dev/venvs/pc-csv/bin/python -m pytest -q tests/test_pdf_pages.py tests/test_pdf_structure.py tests/test_verify_pdf_pages.py tests/test_pdf_query_edges.py tests/test_pdf_final_closure.py tests/test_pdf_page_tree_indirection.py tests/e2e/test_pdf_roundtrip.py tests/e2e/test_pdf_pages_evidence.py tests/e2e/test_pdf_retrieval_quality.py tests/e2e/test_pdf_query_edges_runtime.py tests/e2e/test_pdf_final_closure_runtime.py tests/e2e/test_pdf_indirect_page_tree_roundtrip.py`

## public503-command.json

exit=0；驱动秒数=72.110；see JSON/raw output

`/home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-page-tree-compat/public503.py`

## sample-scan-command.json

exit=0；驱动秒数=137.902；see JSON/raw output

`/home/dev/venvs/pc-csv/bin/python scripts/verify_pdf_pages.py --pdf /mnt/d/OceanBase-2026/wsl-tmp/bench/pdfs/3M_2022_10K.pdf /mnt/d/OceanBase-2026/wsl-tmp/bench/pdfs/ADOBE_2022_10K.pdf /mnt/d/OceanBase-2026/wsl-tmp/bench/pdfs/AES_2022_10K.pdf /mnt/d/OceanBase-2026/wsl-tmp/bench/pdfs/AMAZON_2022_10K.pdf /mnt/d/OceanBase-2026/powercontext-pdf/competition/challenges/source-03-pdf-retrieval/workload/public/pdfs/PEPSICO_2022_10K.pdf --output outputs/pdf-page-tree-compat/sample-scan.json`

## verified-81-holdout-command.json

exit=0；驱动秒数=46.768；DONE verified holdout 51

`/home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-page-tree-compat/quality81.py verified holdout`

## verified-81-old27-command.json

exit=0；驱动秒数=108.340；DONE verified old27 27

`/home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-page-tree-compat/quality81.py verified old27`

## verified-81-positions-command.json

exit=0；驱动秒数=18.542；DONE verified positions 3

`/home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-page-tree-compat/quality81.py verified positions`

## verified-financial-command.json

exit=0；驱动秒数=114.695；see JSON/raw output

`/home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-page-tree-compat/financial.py verified`

## quality-checks-closure.json

exit=0；驱动秒数=0.146；see closure-ruff.log

`/home/dev/venvs/powercontext-dev/bin/ruff check --no-cache --no-fix src/powercontext/sources/pdf_pages.py tests/test_pdf_query_edges.py tests/e2e/test_pdf_query_edges_runtime.py tests/test_pdf_final_closure.py tests/e2e/test_pdf_final_closure_runtime.py tests/test_pdf_page_tree_indirection.py tests/e2e/test_pdf_indirect_page_tree_roundtrip.py`

## quality-checks-closure.json

exit=0；驱动秒数=0.107；see closure-format.log

`/home/dev/venvs/powercontext-dev/bin/ruff format --no-cache --check src/powercontext/sources/pdf_pages.py tests/test_pdf_query_edges.py tests/e2e/test_pdf_query_edges_runtime.py tests/test_pdf_final_closure.py tests/e2e/test_pdf_final_closure_runtime.py tests/test_pdf_page_tree_indirection.py tests/e2e/test_pdf_indirect_page_tree_roundtrip.py`

## quality-checks-closure.json

exit=0；驱动秒数=1.171；see closure-ty.log

`/home/dev/venvs/powercontext-dev/bin/ty check --python /home/dev/venvs/pc-csv/bin/python --python-version 3.12 src/powercontext/sources/pdf_pages.py tests/test_pdf_query_edges.py tests/e2e/test_pdf_query_edges_runtime.py tests/test_pdf_final_closure.py tests/e2e/test_pdf_final_closure_runtime.py tests/test_pdf_page_tree_indirection.py tests/e2e/test_pdf_indirect_page_tree_roundtrip.py`

## 范围与未验证

- 三题38通过不是声称原Windows CRLF fixture被修正：该原文件未变，Pi镜像10文件与Git blob逐字节相同。
- 16项OceanBase后端测试需要专用数据库，NOT VERIFIED，没有新增skip。
- 本轮未运行make命令；使用了实际官方pytest路径/配置，不能将之前make缺失的历史退出码冒充本轮执行。
- 6.21.3未重跑，官方冻结质量/隐藏Recall仍NOT VERIFIED。
- 81问和16问的当前端本轮实际重跑，比较基线是上一候选保存的原始记录；没有声称本轮再次执行历史基线。
- 276是不同PDF测试总数，后续独立重复运行的2项不能再次相加。
