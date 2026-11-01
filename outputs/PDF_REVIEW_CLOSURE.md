# PDF 审核问题闭环报告

基线：7bf3154a06eead29c455f3ef1e73796a147e7776。开始时分支 competition/source-03-pdf，工作区干净。最终提交 SHA 由提交完成后的回复提供；源码 SHA-256 和实测环境记录在 review-7bf3154/manifest.json。

## 修改及证据

1. free/deleted Contents：保留原始 IndirectObject，在解引用前检查锁定 pypdf 的 xref_free_entry（含其65535对象状态索引），再解引用。禁止把free引用或恢复出的已释放旧对象当成正文/空白。缺失Contents、直接null、真实存活的间接null、空数组和合法空流继续接受。流数组逐项验证；缺失对象、错误类型经页级路径转为 ValueError，整文档不返回部分页。
2. 概念索引：为规范化键存储完整既有概念组，查询时排除原始词，避免后加入的复数覆盖单数到复数扩展。没有新增财务词表或调权重。
3. 问题尾词：取消20词截断；原始内容词优先完整保留。40项预算只约束额外扩展，有超过40个原始词时保留全部原词、不再追加扩展。查询调用量因而随原始内容词数量增长；不宣称任意长问题仍限制为40次调用。

新增测试覆盖：传统xref中free对象generation 0/1、匹配/过期generation引用、直接Contents/数组内引用的8种组合；数组缺失引用；真实间接null；单复数检索；超过20和40词的尾部关键词；真实SQLite Memory入库、重启后以复数或尾词检索精确引用。原有完整字节链路、空白页、修订身份、重复入库、pipeline失败重启重试测试继续执行。

锁定版实际源码已检查：PdfReader.get_object 有对free条目返回 NullObject 的路径，非严格模式也可能从旧对象字节恢复引用。因此只检查最终解引用类型不足。

## 实际测试

专用新建副本：/tmp/pc-pdf-review-NmrWIb；未覆盖其他worktree，未改写.git。Windows Git负责现场核验和本地提交。复用环境 /home/dev/venvs/pc-csv：Python 3.12.16、pypdf 6.19.0、pytest 9.0.2。

- PASS：官方PDF acceptance首次运行6 passed，exit 0，包含503页完整财报。
- PASS：最终官方PDF + CSV + Pi acceptance组合38 passed，exit 0。
- PASS：最终PDF单元及真实E2E共57 passed，exit 0。
- PASS：CSV/Pi产品回归及PDF doctest共95 passed，exit 0。
- PASS：新增概念和尾词两项单元测试在基线上2 failed，exit 1；真实Memory受控样例在基线上2 failed，exit 1，修复后两项均通过，包含于57项中。
- PASS：free-xref基线复现有2 failed、3 passed，exit 1；增加generation组合后的全部新增损坏测试在最终57项中通过。
- PASS：Ruff check --no-fix、format --check、ty check修改的3个Python文件；源码和产品测试的git diff --check通过。完整提交保留pytest原始日志的尾部空白，因此包含日志的全量diff检查会报告空白告警；未为消除告警改写原始实验输出。
- FAIL（已定位的环境输入问题，未掩盖）：初次组合37 passed、1 failed，exit 1。Windows Git默认archive转换CRLF，Pi冻结输入SHA不符。使用 git -c core.autocrlf=false archive 从原提交精确导出测试副本后，输入SHA为清单规定的381ed5d1e98494ae33bae23c6d8dade8487182a2734c60aa325b9cbbd1f629a5，CRLF计数0，最终38项全过。原worktree和官方断言、冻结内容均未修改。
- 未运行：整个无关产品测试树、模型/外部数据库的opt-in测试；本轮未重复前轮停滞的全套运行。

## 五份PDF全页扫描

文件来自现有本地公开原始PDF路径；读取PDF字节、封面文字、完整SHA-256确认文件身份。四份native探针PDF与Windows扫描文件逐一SHA匹配；没有访问FinanceBench答案/问题标注，也没有联网验证远端来源或固定revision归属。

每页经真实Source定义生成标准投影，并逐页调用Memory实际normalize_text；没有截断、改投影或绕过校验。以下最大投影字节数与最大规范化字节数相同，括号为物理页码：

- 3M：252页，6867字节（p113），超限0页。
- Adobe：99页，6729字节（p24），超限0页。
- AES：257页，7660字节（p99），超限0页。
- Amazon：81页，6541字节（p15），超限0页。
- PepsiCo：503页，4951字节（p19），超限0页。

1192页全部解析成功，未出现拒绝。原始页面正文最大值分别6855、6714、7647、6525、4934字节；以上容量数字另计document_id和换行。canonical额外边界实测8192接受、8193拒绝，原生Memory行为未修改。完整摘要、来源路径、封面片段、最大页及错误清单见pdf_scan.json。

重要限制：1192不等于题面1151，相差41页。因此不能声称这五份恰好是正式评测集合。需向主办方核对正式PDF清单/版本/摘要以及页数口径，不能通过删页凑数。实际扫描文件未发现容量冲突；一般超长页仍受8192上限约束。如果正式清单存在超限页，应先确认完整页固定pipeline与Memory容量契约，不能截断、伪装多页或绕过校验。

## 跨文档受控A/B

原始cross_doc_probe.py实际执行两次，同一锁定环境、同样689页、同样16个自建问题及目标页、每文档独立Scope、真实SQLite Runtime和Memory。before使用基线源码独立快照，after使用最终源码。原脚本source_commit字段硬编码为旧值，不能用作版本证明；实际参数与源码哈希见manifest.json，原始结果未被篡改。

- Recall@20：16/16 → 16/16，没有目标页从前20丢失。
- Recall@10：14/16 → 15/16。
- Recall@5：11/16 → 12/16。
- 平均目标排名：5.438 → 4.562。
- Adobe p41：9→4；AES p183：13→7；Amazon p32：15→11。
- 退步：AES p132：1→2，仍在前20；其他题排名不变。

受控合成样例证明单复数遗漏与尾词丢失得到修复；跨文档结果只评估本轮合并变化，不把所有排名变化分别归因于某个补丁。运行有并发任务，不做延迟改善结论。16题不是官方Recall@20，逐题数据和完整日志已保留。

## 真实命令与退出码

在专用副本执行（P=/home/dev/venvs/pc-csv/bin/python）：

```bash
cd /tmp/pc-pdf-review-NmrWIb/competition
PYTHONPATH=../src:. PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 $P -m pytest -q -c pytest.ini --confcutdir=. challenges/source-03-pdf-retrieval/acceptance challenges/source-01-table-evidence/acceptance challenges/source-02-pi-history/acceptance
# exit 0, 38 passed
cd ..
PYTHONPATH=src $P -m pytest -q tests/test_pdf_pages.py tests/e2e/test_pdf_pages_evidence.py tests/e2e/test_pdf_roundtrip.py
# exit 0, 57 passed
PYTHONPATH=src $P -m pytest -q tests/test_csv_rows.py tests/test_pi_session.py tests/e2e/test_csv_row_persistence.py tests/e2e/test_pi_session_capture.py --doctest-modules src/powercontext/sources/pdf_pages.py
# exit 0, 95 passed
PYTHONPATH=src $P /mnt/d/OceanBase-2026/powercontext-pdf/work/review_scan.py outputs/pdf_scan.json
# exit 0; executed script retained as scan-script.txt
$P /mnt/d/OceanBase-2026/wsl-tmp/bench/cross_doc_probe.py /tmp/pc-pdf-review-NmrWIb/baseline-src /tmp/pc-pdf-review-NmrWIb/outputs/probe-before.json
$P /mnt/d/OceanBase-2026/wsl-tmp/bench/cross_doc_probe.py /tmp/pc-pdf-review-NmrWIb/src /tmp/pc-pdf-review-NmrWIb/outputs/probe-after.json
# both exit 0
```

## 结论

建议重新交DeepSeek只读复审，重点看free状态和generation处理是否误拒合法修订、长问题调用量，以及1192/1151数据集不一致。

官方冻结每页词项数、标注证据召回、标注整页F1、各隐藏分组Recall@20仍未验证；本轮没有任何官方得分证据。不push、不merge、不tag、不提测。下一轮提测决策应等待复审及数据清单核实。
