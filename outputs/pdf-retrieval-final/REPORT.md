# PDF Retrieval 定向修复与验收

日期：2026-10-30。项目：`D:/OceanBase-2026/powercontext-pdf`。分支：`competition/source-03-pdf`。

修复前完整 SHA：`0f43da9c2ad18d66e32bf44a69ec5b07e5652e40`。修复提交 SHA 使用本报告所在 Git 提交的完整 SHA，执行 `git log -1 --format=%H -- outputs/pdf-retrieval-final/REPORT.md` 获取；聊天交付同时给出完整值，避免在提交内循环嵌入自身哈希。

**本地检索缺陷已修复，官方质量门仍未验证，不建议据此直接官方提测。** 没有官方失败阶段、正式文件映射和冻结质量数据，不能证明原先官方失分只由本次修复的排序缺陷引起。

## 1. 基线、契约和保护范围

开始时分支和 HEAD 与现场一致，跟踪文件无修改。已有三个未跟踪交付：`outputs/PDF_SCORE_GAP_AUDIT.md`、`outputs/pdf-retrieval-quality-investigation/`、`outputs/pdf-retrieval-minimal-fix-validation/`。共174个文件已记录原始 SHA，后续核验未改动；旧277条阶段记录和81查询输入/历史结果保留原样。

已读取官方 instruction、当前 PDF 实现、历史审计、两份质量实验报告、实验驱动、两条 capex 失败的真实请求/排名及全部81查询指标。官方冻结版本 `9db1753434162c0aa7c9f1189a1722e617880a52` 在本地存在且为 HEAD 祖先。缓存官方 `upstream/2026-competition` 为 `dab240063bfcfa7917898dc44da4baadb3747bd0`；读取了本地冻结版本的 Analyzer、Memory admission 与 RRF 源码，以及缓存 competition 题面。GitHub 页面读取失败，未声称缓存引用是远端当前最新状态，也未 fetch 或更改引用。

官方契约落实状态：

- 模块、两输入模型、parse/search 签名和 tuple 返回：保留；PDF 专项实际导入与行为测试通过。
- 原始字节摘要、全部物理页、空白页、空密码权限、损坏文档 ValueError 原子失败：解析代码不改，现有字节级/结构/解析测试继续运行。
- `pdf-page`/版本`1`、CAPTURED、身份三元组、固定 `DOCUMENT_ID\nPAGE_TEXT` 投影及恰好三个 metadata 字段：不改，测试继续通过。
- scoped Memory 搜索、真实 citation、get 回查、limit/不同页、重复提交、重启和旧修订：原链路保留并实际回归。
- 每页冻结词项90%–110%、官方 Evidence Recall≥0.95、整页F1≥0.95、正式各组Recall@20≥0.70：**UNKNOWN**。本地合成指标和引用非空不替代它们。

`scope-verification.json` 按 AST 对比，生产变更仅限检索：新增 `_merge_page_rankings`，为私有 `_Lookup` 增加原词角色，并修改7个检索函数：`search_pdf_pages`、`_collect_candidates`、`_rank`、`_query_lookups`、`_collect_terms`、`_query_terms`、`_tokens`。解析器、Source身份/投影、引用回读模块均未改；Runtime/Memory、依赖、Schema、官方 acceptance、冻结文件均未修改。

## 2. 根因与修复

### 同概念重复投票

原实现将 income/profit/earnings 等同一组的各路 RRF 分数独立累加。竞争页能因重复表述获得多票，超过含正确公司及原词的目标。两层分数符号没有错误；缺陷在外层融合语义。

修复按已有财务概念组及词形构造去重的查询组，每个组在一个候选页上最多贡献一次。候选池内出现较少的组获得更高权重：`log(1 + 候选数 / 匹配该组的候选数)`，匹配组权重求和。没有新增财务词表或公司白名单；同义词既可提供匹配，又不会因多种表述重复加票。

### 逐词截断导致已召回页的贡献归零

原实现只认各词40条返回中的成员，目标虽由公司词进入池，其他实际存在于该页的原词可能因各路截断未计分。

修复直接检查真实 MemoryHit 正文中的查询组覆盖，不再以某个逐词窗口是否包含该页来判断该页是否存在证据。原词/概念 lookup 仍负责召回，逐词深度没有调参。多词问题在预算有余量时增加完整原问题 FTS 作为补充召回；该路权重为0，只提供候选，**不会获得无条件排名优先权**，也不挤掉原词。

### 同义改写回退

B/C 曾把全句部分匹配当作第一排序层，21个 `BetaCo capex amount` 页面将 `ArborCo capital spending` 挤到第22。

修复允许原词或已有同义组共同形成证据，不要求全文所有词同时存在；候选池频率可以区分稀有公司词与大量页面共有的 amount。概念路线以加权组覆盖乘以 `1 + 1/完整问题原生排名` 的有界因子排序（该路未命中则乘1，最大乘2），以最强词路分数和ordering破同分；原词路线独立累加实际原词lookup贡献，完全不含扩展票。两条排名交错并去重，概念路线先取一条，再取原词路线一条。不复用B/C的硬锚定层。

对固定一页一entry的pipeline，这可保留两路线各前10个候选在合并前20中，避免单一信号占满预算；它并不保证两路原先各自第11–20都保留。多Source/重复页仍通过原有get筛选与去重处理。

第一版仅用概念覆盖在真实共享财报上使Adobe第54页从基线第1跌出Top20；仅加有界全句因子仍未恢复。最终保留独立原词路线后该页回到第2。两个未接受候选及最终结果分别保存在根目录、`refined/`、`accepted/`和financial各阶段文件中，没有改动目标或掩盖退步。

### 短词与标识

保留混合字母数字及点/连字符标识；短大写词、显式引号词可保留，普通短词/停用词继续过滤。上下文允许专业缩写作为内容词。FYyyyy仍按年份查找；数字编号不再被一概删除。单一短标识、数字或复合标识查询以正文边界匹配筛选，减少股类等部分匹配。没有全局取消短词过滤，没有对US、3M、公司名或问题ID硬编码。

搜索最多256次、命中/get最多10240、来源fan-out及取消传播保留。257个原词仍在任何Memory搜索前明确失败；预算测试继续通过。没有新增模型、在线检索或公共API变更。

## 3. 新增产品回归与基线失败

新增 `tests/e2e/test_pdf_retrieval_quality.py::test_original_and_paraphrased_pages_survive_competition_and_restart`，7组参数：

- 原词与21页重复概念竞争。
- 45页竞争下原词窗口截断。
- capex amount 对 capital spending 同义改写。
- 含年份的 capex 同义改写。
- 3M、US、17 三种标识/编号。

全部使用与实验目标不同的公司名、真实 PDF 字节→解析→两个文档共享scope→真实SQLite入库→关闭→重开→search→get，断言正确修订的目标页排第一、正文一致。

修复前实际 **5 failed / 2 passed，pytest退出1**，见 `baseline-quality.log`。修复后均通过。没有删除、跳过或弱化任何历史测试断言。

## 4. 冻结81查询回归

沿用前轮完全相同的冻结输入、目标集合和34个隔离数据库，协议 SHA：`0cf137e385276c8be9e0504349cdfcbe5b78b5ac048deeded78ec7b80ac43938`。不改数据获取好成绩。每查询当前生产调用3次并回查真实citation，校验重复结果和Memory head稳定；共243次检索调用。实际执行的生产函数没有被原型替代。

71个正例、10个负例、101个目标页出现次数，结果：

- 全集：原生产58/101→修复后 **101/101 Top20**；MRR@20 **0.2931→1.0000**，相对原生产无Recall或MRR回退。
- 旧压力27项：**9/27→27/27**，MRR=1。
- 候选前/中/后3项：**0/3→3/3**，目标均第1。
- 新构造集合：**49/71→71/71**，MRR=1.0000；`semantic-capex`及`capex`均第1，没有B/C的22/7名回退。
- 十个负例全部零返回；按固定目标标签计算非目标返回727条，原生产754条。Top20中非目标不等同于人工判定完全无用。
- 最多11次搜索；平均每题3次中位耗时的均值约0.3454秒。并行执行、追踪开销和缓存未严格隔离，不据此声称严格性能优胜。

最终81查询数据以 `accepted/` 为准；`comparison-final.csv`逐题包含旧/新Recall、MRR、目标位置、非目标返回、候选数、调用数和耗时；`retrieval-final-summary.json`列出最终分层与回退清单。根目录与`refined/`结果均是中间候选，不能引用为最终源码结果。81份原始查询记录、候选与得分、输入协议和最终三组结果完整归档在 `retrieval-final-evidence.zip`（含85个数据文件及命令日志），未修改历史目录。

这81项包含高度相关的压力模板和人工构造数据，已被用于开发，**不能作为新的盲测或官方Recall通过证据**。组覆盖和候选池频率并非语义模型；有限词表、池内频率偏差、未知财报多页证据分布仍有泛化风险。

### 共享真实财报的16个历史自建目标

在同一五文档1192页集合复用历史自建16问/目标，逐题问题和目标与历史depth40记录严格匹配。最终目标Top20覆盖 **14/16→15/16**，没有基线已命中的目标跌出Top20；MRR **0.4517→0.4247**，因此不是全面排名提升。AES第183页仍未命中；3M分部等题有排名退步，完整逐题数值见 `financial-final-summary.json`。不可将15/16称为官方Recall。最终5个公开问题在此共享样本集合也都有20条精确引用，不能把该分组当作正式分组。

## 5. 解析质量与容量

### 独立构造正文

对冻结输入的897个物理页，用题面正则 `[a-z]+|\d+`、小写词频多重集合，与PDF生成前的独立原始正文逐页比较。页数全部一致，生成正文词项数比例均符合90%–110%，最小全文F1与生成正文词项召回均为 **1.0**。脚本、逐页数据见 `parse_quality.py.txt`、`constructed-parse-quality.json`。

这只能证明这些简单可控页面无文本损失，**不是FinanceBench标注的Evidence Recall或整页F1**。

### 五份原始PDF扫描

当前解析器、原生strict reader、直接对象offset完整性、物理页顺序及标准投影/真实normalize_text检查：

- 3M：252页；最大规范化投影6867字节，第113页。
- Adobe：99页；6729字节，第24页。
- AES：257页；7660字节，第99页。
- Amazon：81页；6541字节，第15页。
- PepsiCo：503页；4951字节，第19页。

五份均PASS、零超限，总1192页。每份SHA、版本、检查范围、原生/产品页数及异常字段见 `scan-619.json`，原始日志见 `scan-619.log`。扫描是结构/投影/normalize检查，不能冒充五份全部真实Memory入库。

1192与正式1151的41页差异仍未解决。公开 workload 只确认PepsiCo身份；另外四份仅作为公开原始PDF样本。没有裁页、重编码或更改统计凑数。需要主办方确认正式文件名、完整SHA、document_id与分组映射。

### 503页真实Memory链路

使用公开 workload 的正式document_id及SHA，真实固定EvidencePipeline：全部503页入库；整批重复提交后flush未处理新Source、head不变；两次重开均503条，累计1006次逐页精确get验证正文及SHA。最大实际规范化投影4951字节。

每次重开运行5个公开问题，均返回20个不同页的真实citation，并逐条get核对正文/文档SHA/物理页号。全页回查在本轮首个候选时执行，解析/身份/入库/get在最终源码中AST均未改；当时10次查询身份和页号见 `public503.json`。最终公开单文档查询由 `pdf-acceptance-final3-*` 重新运行；共享五文档查询另见 `financial-accepted.json`。没有gold，因此只报告引用有效性，不报告公开证据页Recall达标。

8192字节限制、投影和物理页边界没有修改。正式未知文件或document_id仍可能触发容量冲突，禁止截断/伪造多页绕过。

## 6. 实际测试矩阵与限制

Python均为3.12.16。官方环境为pypdf6.19.0；6.21.3使用既有隔离包目录，未安装或修改依赖。实际版本路径见 `version-619.log`、`version-621.log`。

两个版本分别执行（最终源码命令标记final3，较早候选记录保留但不代替最终验收）：

- PDF结构、单元、扫描器、E2E及新增回归：**141 passed，退出0**，见最终源码的 `pdf-final3-619.log`、`pdf-final3-621.log`。
- 最终源码的PDF公开acceptance单独执行另见 `pdf-acceptance-final3-619.log`、`pdf-acceptance-final3-621.log`，6项通过、退出0。CSV/Pi代码未改，合跑及基线失败记录保留。官方PDF/CSV/Pi合跑：**37 passed / 1 failed，退出1**；PDF与CSV通过，Pi失败于 `converted-pi.jsonl` SHA冻结断言，见 `acceptance-619.log`、`acceptance-621.log`。
- CSV/Pi产品回归与PDF doctest：**95 passed，退出0**。
- Ruff、格式检查：退出0；最终类型检查：退出0。最初新增测试缺少scope非None收窄，类型检查退出1，补上断言后通过，未弱化运行时行为。
- `make -C competition test-pdf PYTHON=...`：**退出127**，WSL无make；执行了Makefile中的官方等价pytest，未将自定义命令冒充Make执行成功。

Pi基线对照：在原始提交src归档上、使用相同未修改workload重跑，**14 passed / 1 failed，退出1**，仍为同一SHA断言。`pi-fixture-comparison.json`显示工作区该文件有3处CRLF，原始提交blob及仅LF规范化后的SHA均等于冻结expected值。**未修改冻结文件来消除此失败**。

完整Runtime/Memory大回归：本轮首个候选与原始提交源码均为 **618 passed、16 skipped、完全相同9项failed，退出1**。失败涉及日志捕获/关闭的日志stream；两版将这9项单独执行均9 passed。完整基线结果、9项清单和实际命令见 `baseline-runtime-full.log`、`runtime-dev-619.log`、`runtime-closure-commands.json`。这些是本环境整套顺序下可复现的既有失败，不是全绿；没有修改Runtime或测试来消除。此后仅PDF检索函数变化，未再次重复这套已确认的基线失败；最终PDF专项与常规回归已重跑。直接相关Memory/Runtime子集 **74 passed、16 skipped，退出0**。官方精简环境首次两版均因缺少typer/platformdirs/fastapi/fastmcp等包出现9个收集错误、退出2；这不是测试通过。使用现有Python3.12开发环境和锁定包路径补跑，不安装依赖。

实验脚本曾发生两类纯证据脚本错误：首次503全量回查错误读取 `MemoryEntryVersion.memory_ref`，修正为列表返回的Memory head后完整重跑成功；首次基线Pi对照漏关插件autoload，另保存原失败日志并按官方环境重跑。结果不隐去失败，也不将失败尝试计入PASS。

## 7. 复现入口

完整argv、cwd、环境、退出码和耗时以 `commands-619.json`、`commands-621.json`、三个 `*-command.json`、`supplement-commands.json` 为准；独立调用补充见 `additional-commands.json`。

主要实际命令，在当前项目运行：

```powershell
wsl -e /home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-retrieval-final/matrix.py 619
wsl -e /home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-retrieval-final/matrix.py 621
wsl -e /home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-retrieval-final/run_accepted.py old27
wsl -e /home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-retrieval-final/run_accepted.py positions
wsl -e /home/dev/venvs/pc-csv/bin/python /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-retrieval-final/run_accepted.py holdout
```

`*.py.txt`为本轮脚本原样副本。复现需恢复到work目录；81查询需将归档中的冻结协议/哈希放入新输出目录。请另设输出目录，勿覆盖本次原始结果。矩阵driver会跳过已有command记录，若要全新复跑，应使用新的输出路径。

诊断字段注意：首个候选沿用旧A追踪器时将扩展命中次数误标为应用投票次数，已仅依据原请求纠正该诊断字段；原档案保留为 `retrieval-evidence-raw-trace.zip`，见 `trace-normalization.json`。最终accepted追踪器已直接修正，不改检索输出、排名或输入。

## 8. 剩余风险与交付判断

1. **外部阻塞**：正式五份文件、1151页、document_id/分组未确认；不得把本地五份1192页改称正式集。
2. **官方质量未知**：没有官方冻结词项数、Evidence Recall/F1、隐藏分组页召回或阶段错误。不能宣称本题已得50分。
3. **泛化仍需审核**：既有概念组有相关而非严格同义的词；池内频率不等于全语料IDF；短标识大小写/词边界规则有未知输入兼容风险。没有继续增加词表或调参追分。
4. **解析兼容性**：本轮保持解析器冻结；五份样本成功不证明所有PDF生产者兼容，未获得实际解析失分证据。
5. **容量**：仅核实样本未超限；正式投影与Memory8192冲突若出现，需要主办方说明，不能自行绕过。

本轮可交独立只读审核：生产检索修复、7组真实重启回归、冻结81查询完整比较、503页全量引用证据及所有失败/环境限制。官方提测就绪结论保持 **BLOCKED（正式数据/官方质量验证不足）**。没有push、merge、tag或官方提测；完成本地交付后停止。
