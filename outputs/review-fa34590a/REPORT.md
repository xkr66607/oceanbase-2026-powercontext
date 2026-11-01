# PDF 定向修复与双版本验证报告

修复前SHA：fa34590acaf27dcaa794f9299f46ed7f687176cc。目录D:/OceanBase-2026/powercontext-pdf，分支competition/source-03-pdf；开始与收到完整报告后再次核验均为同一HEAD、干净工作区。本轮已完整阅读用户提供的DeepSeek第三轮审核原文。修复后SHA见最终交付回复；源码摘要在manifest.json。

## 本轮修复

- xref偏移：将startxref、Prev和实际读取位置按PDF空白/注释归一到同一个token偏移，再记录和比较。传统表和xref stream使用同一规则，Prev归一化后交还pypdf；hybrid XRefStm入口也归一化。嵌套trailer异常被父类捕获后仍保留真实cause，初始化最终失败，不再把所有异常误称为循环。
- 长问题硬预算：最多256次scoped Memory.search，原词与扩展合计。超过预算在第一次Memory调用前抛ValueError，明确包含所需次数/上限，不截词、不返回部分引用。45、100、256词逐词查找；257词明确拒绝。请求仍串行，不新增内部墙钟超时；调用方取消直接传播，测试确认没有继续搜索或返回部分引用。
- 缓存路径：先验证对象仍live且generation正确，再比较对象位置/状态及已校验缓存对象身份。只有同一已验证对象才快速返回；首读仍检查对象头。缓存计量测试验证第二次读取零seek/read，且缓存命中前free与superseded状态仍拒绝。
- 结构断言：每种损坏检查ValueError及cause链中的具体原因，包括freed object、ObjStm strict failure、Count、offset、循环、坏xref行、嵌套Unexpected type；保留合法null、空白、空数组和空流的正向测试。
- 补可复现扫描脚本scripts/verify_pdf_pages.py，逐文件独立子进程，默认180秒上限，记录native strict与产品解析、版本、SHA、页引用、最大规范化投影字节数、耗时及异常stderr。
- 补完整批次重复导入和多次Runtime关闭重开产品测试：两个独立数据库分别保存单文档组和双文档组，逐轮打印处理量、Source日志数量、Memory head/version计数和重开后实际citation/metadata。

256是本轮新增的产品成本策略，不是官方已确认限制。它消除了搜索调用数无上限问题，但代价是拒绝更长问题；也不保证任何CPU环境下256次查询都能在固定时间内完成。不能把这项策略写成官方兼容性已证明；仍需Reviewer评估，并向主办方确认问题长度/预算。原有词表、概念扩展、词形修复、候选深度40和排序分数未变。

## 真实环境与结果

两版均用Python 3.12.16。6.19.0为/home/dev/venvs/pc-csv；6.21.3为独立副本v621/，复制当前worktree已安装的纯Python包及6.21.3 dist-info，经__version__、distribution version和模块路径三项核验。未安装依赖、未改共享环境或产品锁文件。专用目录/tmp/pc-pdf-r4-NoM7Wc，不是其他活动worktree。

- pypdf 6.19.0：冻结代码PDF结构/单元/真实E2E 92 passed，exit 0；公开PDF/CSV/Pi acceptance 38 passed，exit 0；必要CSV/Pi产品回归与PDF doctest 95 passed，exit 0；五PDF双解析扫描exit 0。
- pypdf 6.21.3：同样92 passed、38 passed、95 passed，全部exit 0；五PDF双解析扫描exit 0。
- 定向基线对照：在6.19.0环境用原fa34590a源码快照运行15项新增定向用例，12 failed、3 passed，exit 1。失败包含循环漏检、合法空白兼容、缓存I/O、嵌套异常原因及超预算行为，不把12项全算作循环漏洞。原始失败详情见baseline.log。
- Windows Ruff check --no-fix、format --check、ty check，覆盖全部5个变更Python文件，exit均为0；原始输出和完整参数在quality.json及对应log。源码/脚本/测试git diff --check通过。
- 原样Make目标实际尝试exit 127：本环境make未安装。没有把pytest替代称为Make通过。官方pytest配置和原始acceptance未修改。
- 未运行整个无关测试树和外部模型/数据库opt-in测试；未将以前的环境失败冒充本轮通过。

每条真实命令、cwd、PYTHONPATH、退出码、日志与进程超时上限分别保存在commands-619.json、commands-621.json。runner-script.txt保留实际矩阵脚本；focus-frozen-*.log是最终92项测试的逐阶段原始日志。

## 明确的重启、重复和分组证据

公开acceptance调用的selftest_support.source_acceptance.persist原本就有重复首条提交及多次Runtime打开路径，不能只按checks.py内open次数判断。本轮新增产品测试进一步覆盖完整批次重复和显式阶段日志，不修改官方helper。

两个版本各自的focus-frozen日志均记录：

- single组独立库：首次处理2页，重复批次处理0页；Source日志2，Memory head/version始终2/2；每轮均关闭Runtime后重新打开、重新for_scope、搜索并memory.get，返回同一条真实页面引用。
- collection组另一个库：首次处理4页，重复批次处理0页；Source日志4，head/version始终4/4；每轮重开后两条真实页面引用，document_id仅限该组blue/green，旧citation仍可回查。

组间不合并结果。此处是产品级构造测试和公开503页验收证据，不是未知正式五份/24问的测试证明。

## 可复现扫描与41页专项调查

命令示例（逐个传入同样五个已存在的公开PDF，不下载问答或证据）：

```bash
cd /tmp/pc-pdf-r4-NoM7Wc
PYTHONPATH=src /home/dev/venvs/pc-csv/bin/python scripts/verify_pdf_pages.py --pdf /mnt/d/OceanBase-2026/wsl-tmp/bench/pdfs/3M_2022_10K.pdf /mnt/d/OceanBase-2026/wsl-tmp/bench/pdfs/ADOBE_2022_10K.pdf /mnt/d/OceanBase-2026/wsl-tmp/bench/pdfs/AES_2022_10K.pdf /mnt/d/OceanBase-2026/wsl-tmp/bench/pdfs/AMAZON_2022_10K.pdf competition/challenges/source-03-pdf-retrieval/workload/public/pdfs/PEPSICO_2022_10K.pdf --output outputs/scan-619.json --timeout 180
# 6.21.3使用PYTHONPATH=v621:src，输出scan-621.json。
```

两版结果完全一致：每份的native strict页数、原文件根/Pages/Count、唯一间接页引用数量、产品页数均一致，无重复页引用。最大规范化标准投影字节数包含document_id、换行和正文：

- 3M：252页，最大6867字节（p113），超限0。
- Adobe：99页，6729字节（p24），超限0。
- AES：257页，7660字节（p99），超限0。
- Amazon：81页，6541字节（p15），超限0。
- PepsiCo：503页，4951字节（p19），超限0。

总计1192页。样本SHA与上一轮已核验的固定revision上游SHA一致。本轮未观察到产品导致的重复枚举或Count差异；这不是独立PDF引擎的完整合法性证明，也不能解释未知正式选集的1151页。详见scan-*.json、scan-*.log和page-count-investigation.json。native/product耗时有真实记录，但两个版本并行运行且有缓存预热，不作严格性能优劣结论；缓存优化的确定证据是重复读I/O为0。

逐页normalize_text只是容量扫描，不冒充完整Memory入库。完整链路另由公开acceptance与上述产品级E2E证明。前四份样本以stem作为document_id，不代表未知正式ID。只有PepsiCo被公开cases.json明确列入正式公开部分。

## 官方公开材料与外部阻塞

本轮重新读取当前instruction.md和public/cases.json，摘要保存在official-materials.json。公开材料仍只有一个PepsiCo case、503页、5个问题；题面仍写5份、1151页、24问。没有取得新的完整正式清单或分组。1192/1151相差41页，原因未定，未裁页、改输入或挑选其他PDF凑数。

需要主办方提供或确认：正式五份文件名及SHA、document_id、评测数据库/分组映射、1151页对应版本，以及允许公开的质量核验口径/结果。不能要求或读取未授权隐藏答案来完成本任务。

官方冻结词项数范围、evidence-term recall、标注整页F1和各隐藏组Recall@20均未验证。公开acceptance通过和可回查citation不等于证据页命中或50分；本轮没有重跑未改动的候选深度调参实验，保留上一轮40默认值。

## 复现其他命令

```bash
# 正式公开acceptance替代命令，两个版本只更换PYTHONPATH的v621前缀。
cd /tmp/pc-pdf-r4-NoM7Wc/competition
PYTHONPATH=../src:. PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1 /home/dev/venvs/pc-csv/bin/python -m pytest -q -c pytest.ini --confcutdir=. challenges/source-03-pdf-retrieval/acceptance challenges/source-01-table-evidence/acceptance challenges/source-02-pi-history/acceptance
# 最终产品专项（-s保留重复/重开阶段日志）：
cd ..
PYTHONPATH=src /home/dev/venvs/pc-csv/bin/python -m pytest -q -s tests/test_pdf_structure.py tests/test_pdf_pages.py tests/e2e/test_pdf_roundtrip.py tests/e2e/test_pdf_pages_evidence.py
```

精确已执行参数含各组basetemp、环境种子及全部回归文件，以commands-*.json为准。原始pytest日志尾部空白按原样保留，因此含日志的全量diff检查可能提示空白告警；不改写失败记录。

## 剩余风险与交付状态

建议交DeepSeek对新提交只读复审。代码层面的调用硬上限、循环偏移、缓存路径和错误原因测试已有新证据；正式提测仍BLOCKED。

剩余风险：正式数据/分组未确认；未知文件strict、Count和对象头非规范形态兼容性；256查找拒绝策略未获官方确认；未知正式页的Memory容量；官方F1/证据召回/隐藏Recall；私有pypdf hook仅测试6.19.0/6.21.3，未来版本未验证。扫描子进程180秒保护不是产品解析器本身的输入大小/时间限制，不宣称修复了依赖的全部资源风险。

本轮仅当前赛题四工作区及独立测试副本有写入，不push、不merge、不tag、不官方提测。最终本地提交和干净工作区状态在提交后核对。
