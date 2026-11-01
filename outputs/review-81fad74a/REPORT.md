# PDF 第三轮复审准备报告

基线完整SHA：81fad74a47f6b278f7c8e112ca0b3646f1f37e67。分支competition/source-03-pdf，开始时工作区干净。最终SHA见提交后的交付回复；源码摘要、环境、退出码和证据摘要见manifest.json。本报告与实验文件位于outputs/review-81fad74a/。

## 修改范围与已复现问题

产品仅修改src/powercontext/sources/pdf_pages.py。产品测试修改tests/test_pdf_pages.py，新增tests/test_pdf_structure.py。没有修改官方acceptance、冻结输入、评分、Runtime/Memory API、其他worktree或Git连接配置。

锁定pypdf 6.19.0的源码显示：xref stream type 0被跳过；ObjStm缺失目标时非严格路径可返回NullObject；传统xref状态还可能在向后读取/Prev时被旧revision覆盖。仅依赖xref_free_entry或strict=True都不够。

本轮使用内部PdfReader子类，保留从新到旧读取的首个对象状态，区分live/free及generation，阻止旧对象覆盖最新删除状态；覆盖传统表与xref stream。采用strict=True拒绝缺失压缩对象，同时检查直接对象偏移与对象头一致、页树Count与实际页数一致、循环Prev链，并禁止损坏xref行的恢复缓存/整表重建。旧trailer异常即使被pypdf内部捕获也记为失败。解析异常仍统一转换为ValueError，整文档不返回部分页。

严格读取不是未经验证的开关：先在未修改的pypdf strict=True上完整抽取五份1192页样本，再使用冻结后的最终解析器完整解析同一批文件，均成功。此证据不能外推到未提供的正式文件。

字节级结构测试13项：xref stream合法文本、free Contents、free数组成员、ObjStm悬空对象、ObjStm中真实null、增量live替换、增量传统xref删除旧live、增量xref stream删除旧live、损坏startxref、页树Count、对象偏移、循环Prev、损坏xref行。基线10 failed / 3 passed；修复后13项均通过，包含于最终72项专项中。传统free的generation组合、合法空白/直接null/存活间接null/空数组/空流以及失败重试的已有测试也继续通过。

词形仅增加-xes去-es，并让_variants复用_singular，修复taxes→tax、boxes→box，未增加词表或调整RRF。新增两项词形用例在基线失败、最终通过。

## 来源核验与41页差异：未解决正式选集

逐一请求以下固定revision原始PDF（仅访问pdfs，没有访问问答/答案/证据数据），五次HTTP 200，远端字节SHA均与本地文件一致。revision为cc39aeb4afdf33909ee1412188bf89035950c2eb。每份完整URL、实际Windows路径、SHA、字节大小见upstream.json；URL形如：
https://raw.githubusercontent.com/patronus-ai/financebench/cc39aeb4afdf33909ee1412188bf89035950c2eb/pdfs/FILE.pdf

- 3M_2022_10K.pdf：252页；SHA d5cf549543a24b04228fd2af979ff2ca94cf64fb008a789340cb9117fbcfde5d。
- ADOBE_2022_10K.pdf：99页；SHA ce8c716abac26bfa38ae6b71d703112852c8591a4bb19f7c1177beb1dfc87ad2。
- AES_2022_10K.pdf：257页；SHA 9c5de2227534c4d6bf3d805f635bad5d82eddf8e4183a85a3d1311b48b50291d。
- AMAZON_2022_10K.pdf：81页；SHA 084ef3d6031c4b57169b32ae6a878a86ebbcbc7bb868030e3170d04392b4096e。
- PEPSICO_2022_10K.pdf：503页；SHA 7d8a9f3374e429c58f101319e2da8a0e601a89859e1e4f6854163dd5f8ce6b47。

前四份在D:/OceanBase-2026/wsl-tmp/bench/pdfs/；PepsiCo在当前worktree的competition/challenges/source-03-pdf-retrieval/workload/public/pdfs/。

只有PepsiCo被公开workload明确选为正式评测的公开部分。其余四份已确认来自固定revision，但无法从公开材料确认属于正式选集。合计1192页，不是1151页；41页差异仍是外部阻塞，未裁页、改文件或从其他PDF组合猜清单。

需主办方确认：正式五份文件名与SHA、document_id、1151页对应文件版本，以及每份文件在评测组/数据库中的划分。核对前不得声称正式1151页全部安全。

## 容量与真实pipeline证据

冻结解析器逐页生成标准DOCUMENT_ID\nPAGE_TEXT投影，调用真实normalize_text：1192个已核实上游样本页均通过。最大投影和规范化字节数相同：3M 6867（p113）、Adobe 6729（p24）、AES 7660（p99）、Amazon 6541（p15）、PepsiCo 4951（p19）；各超限0页。前四份使用文件stem作为样本document_id，尚不能代表未知正式ID。

normalize_text扫描不等同入库。另用未经修改的公开EvidencePipeline/persist执行完整入库、重复提交、关闭和重开，再通过真实Memory搜索/get回查。只读SQL核对实际测试库：公开PepsiCo库503个Memory head / 503版本；五文档共享库1192 head / 1192版本。具体测试数据库和计数在pipeline-counts.json；citation详情在retrieval.json。本轮样本未触发容量拒绝，没有截断、改变投影或绕过Memory校验。

正式选集仍未知，不能据此排除剩余正式文件中的超限。如果出现正式页超限，应要求主办方明确整页固定pipeline与8192上限的兼容规则，禁止伪装多页或截断。

## 分组与公开查询smoke

题面规定同一数据划分文档集合重启后检索、不同集合分别建库，但没有公开完整分组映射。实际公开workload只有一个文档，故运行public-only；另独立运行五文档共享同一Scope/数据库的shared-five-stress，不能把压力集合叫作正式分组。

公开五问在public-only、depth=40下分别返回：

- financebench_id_01009：20条，1.3108秒。
- financebench_id_00735：20条，1.7096秒。
- financebench_id_01328：20条，1.6677秒。
- financebench_id_03620：20条，2.1801秒。
- financebench_id_04481：20条，1.6812秒。

逐条原生MemoryCitation（memory_ref、entry_id、entry_version_id）、document_id和物理页码保存在retrieval.json；20个公开问题/场景组合均核对非空、上限、不同页和真实get回查。public-only全部指向PepsiCo。共享集合的40/80/120三档也均每问20条，但混入其他公司页；例如两道metrics问题在40档各只有3条PepsiCo引用。没有gold证据，不能判断命中率或官方Recall@20。

## 候选深度受控对照

同一个真实持久化五文档共享库、同一16个自建目标页问题，仅在实验进程覆盖候选深度常量；产品默认未改。候选深度/目标进入候选池/目标进入前20/平均候选页数/平均实测秒数：

- 40：16/16，14/16，223.75页，1.876秒。
- 80：16/16，13/16，350.19页，2.851秒。
- 120：16/16，13/16，436.94页，2.778秒。

这是单目标自建Recall proxy，不能替代官方多证据页指标。候选覆盖未改善，增加的竞争页使proxy变差，因此保留40，不根据公开五问调参。延迟是单次含调用方citation回查的观测，存在其他测试并发，不是统计性能结论。实验期间只追加了解析错误分支；查询函数与已持久化语料未变。完整68次查询输出保留。

## 长问题成本与并发失效：明确取舍

已将原词去重改为set，消除线性membership造成的平方成本；维持串行Memory请求（同时最多1个），扩展和单次候选量有界，保留超过40的所有原始词。MEDIUM未闭环：总搜索调用仍为不同内容词数O(U)，没有固定上限。现有SearchMemoryRequest不支持独立覆盖率策略；把任意长问题合并成一个FTS查询会触发25%覆盖门槛，截断会丢词，直接拒绝或强设超时会新增未约定的失败条件。因此本轮没有静默丢词或假装成本已封顶。调用方可施加取消/时间预算；若需要产品内硬上限，需先确认问题长度/预算契约。

memory.get并发失效：题面规定稳定持久化后的精确回查，未规定并发删除时应跳过。保留原生异常传播，未添加广泛catch吞错；本轮不声称验证并发删除恢复。

## 实际执行命令及退出码

环境：/home/dev/venvs/pc-csv/bin/python，Python 3.12.16，pypdf 6.19.0。专用临时副本/tmp/pc-pdf-r3-zhQeuG。Windows Git以-c core.autocrlf=false archive导出官方competition；保留精确Git blob字节，未修改worktree冻结文件或全局配置。

- 实际尝试make -C competition PYTHON=/home/dev/venvs/pc-csv/bin/python test-pdf test-csv test-pi：exit 127，make未安装（make.log）。未把pytest称作Makefile原样运行。
- 替代命令：在副本competition中，PYTHONPATH=../src:. PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONHASHSEED=0 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 TZ=UTC /home/dev/venvs/pc-csv/bin/python -m pytest -q -c pytest.ini --confcutdir=. challenges/source-03-pdf-retrieval/acceptance challenges/source-01-table-evidence/acceptance challenges/source-02-pi-history/acceptance。最终exit 0，38 passed（含PDF6项与503页）。
- 产品命令：PYTHONPATH=src /home/dev/venvs/pc-csv/bin/python -m pytest -q tests/test_pdf_structure.py tests/test_pdf_pages.py tests/e2e/test_pdf_pages_evidence.py tests/e2e/test_pdf_roundtrip.py。exit 0，72 passed。相同13项结构用例用PYTHONPATH=baseline-src执行：exit 1，10 failed、3 passed。
- 必要回归：PYTHONPATH=src /home/dev/venvs/pc-csv/bin/python -m pytest -q tests/test_csv_rows.py tests/test_pi_session.py tests/e2e/test_csv_row_persistence.py tests/e2e/test_pi_session_capture.py --doctest-modules src/powercontext/sources/pdf_pages.py。exit 0，95 passed。
- 扫描：PYTHONPATH=src /home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/outputs/review-7bf3154/scan-script.txt outputs/scan-frozen.json。exit 0。
- 实验：在副本根目录，/home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/r3experiment.py。exit 0；执行脚本副本保存为experiment-script.txt。首次脚本读取原探针BOM曾报SyntaxError，修正utf-8-sig后重跑；没有修改原探针。
- Windows .venv/Scripts下ruff check --no-fix、ruff format --check、ty check作用于3个变更Python文件，均exit 0。源码/测试git diff --check通过。原始pytest日志保留尾部空白，包含日志的全量diff可能报告空白告警，未改写日志掩盖失败。
- 未运行整个无关产品测试树、外部模型/数据库opt-in测试；本轮官方三题与适用回归通过，未复现Pi CRLF失败。

## 结论与剩余HIGH风险

建议交DeepSeek第三轮只读复审，暂不推送或官方提测。

已确认的xref stream free、悬空ObjStm、增量旧live恢复、坏offset/startxref/Count/循环Prev和坏xref行漏检，均有字节级基线失败与最终通过证据。这里不是通用PDF合法性证明，未使用对象、全部异常拓扑及未知合法文件的strict兼容性未穷尽；内部hook绑定锁定pypdf，应由Reviewer重点审查。

HIGH仍开放：正式文件/分组清单与41页差异；未知正式文件的兼容性与容量；官方冻结词项数、证据词项召回、整页F1和各隐藏组Recall@20。共享样本中14/16 proxy及跨公司混入只能提示泛化风险，不能判定官方过关或失败。长问题总成本硬上限为上述MEDIUM未闭环项。

本轮不push、不merge、不tag、不官方提测。新增提交仅表示有证据的有限修复，不代表已取得50分。
