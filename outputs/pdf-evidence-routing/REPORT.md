# PDF 检索证据保留：定向修复与验证

状态：LOCAL_FIX_COMPLETE / 待独立复审。官方质量与最终得分：NOT VERIFIED。

## 基线与修改范围

- 分支 `competition/source-03-pdf`；HEAD 保持 `74f4147d356ce5f5e58e8e205b34c65964ddf515`。该提交已经出现官方赛题四0分，平台没有给出错误详情。
- 本轮修改1个生产文件 `src/powercontext/sources/pdf_pages.py`，新增 `tests/test_pdf_section_headings.py` 与 `tests/e2e/test_pdf_section_evidence.py`。未删除、修改或弱化旧测试。
- AST 对照见 `contract-proof.json`：40个原有声明的可执行内容不变，只有 `_rank` 改变，另增2个私有 helper；公开 `search_pdf_pages` 的签名及可执行函数体不变。解析器、Source、投影、身份、Memory/Runtime、依赖和候选预算没有改动。
- 旧工作区源码原始字节 SHA 为 `d5a5aa048d583f9e19c15ac00a71444e674186e5126cc51338fc1b2e2591a162`；74提交归档的 LF 源码 SHA 为 `809b36acced98a06cb8dde6a6d5c8b624b8b0674accdf2c87e4d312d130a9b4f`。两者换行口径不同。
- 最终实际测试源码 SHA：`58a244672682c500f59a7187b70d7af9f695ef680746ffeac82db80fe9ca8a45`。

## 已复现缺陷与证据

真实调用链为 PDF bytes → parse_pdf_document → SourceDefinition/投影 → Runtime ingestion → SQLite Memory → scoped Memory.search(mode="fts") → 原词/概念候选评分与融合 → memory.get → MemoryCitation。

旧版候选召回并未漏掉下列必要页面；问题发生在整页内容覆盖、完整问题 anchor 与融合排序竞争之后。相关叙述会重复问题的许多词，真正的报表可能没有问题询问的费用项目。以全文覆盖代替来源章节保留，会把实际证据挤出20。

以下物理页通过独立阅读公开原 PDF 选定，只是必要页面检查，不是官方 gold。未下载、读取 FinanceBench 答案或证据标注。

- `financebench_id_01009`，物理页 5：原词序 11，概念序 4，最终序 8 → 8；旧候选中存在=True。
- `financebench_id_01009`，物理页 6：原词序 9，概念序 1，最终序 1 → 1；旧候选中存在=True。
- `financebench_id_00735`，物理页 26：原词序 28，概念序 39，最终序 未进20 → 11；旧候选中存在=True。
- `financebench_id_01328`，物理页 62：原词序 30，概念序 41，最终序 未进20 → 11；旧候选中存在=True。
- `financebench_id_03620`，物理页 62：原词序 9，概念序 26，最终序 16 → 11；旧候选中存在=True。
- `financebench_id_03620`，物理页 64：原词序 1，概念序 1，最终序 1 → 1；旧候选中存在=True。
- `financebench_id_04481`，物理页 62：原词序 19，概念序 43，最终序 未进20 → 11；旧候选中存在=True。
- `financebench_id_04481`，物理页 64：原词序 2，概念序 2，最终序 3 → 3；旧候选中存在=True。

人工必要页前20覆盖为 5/8 → 8/8。完整逐词候选、评分、排名、章节 facet 见 `baseline-public-trace.json`、`final-public-trace.json` 和 `public-manual-comparison.csv`。这些人工页不能替代官方 evidence-page Recall，也不能单独证明官方0分的唯一原因。

## 生产修复

1. 保留旧融合排序前10不动。其后最多加入4个已有候选中的章节证据，再依旧序接回剩余候选；不创建候选、正文或引用，不增加 search/get 预算。在前10项均为可回查PDF页时，默认 limit=10 的排序不改善；本轮修复针对官方 limit=20 的覆盖窗口。
2. 只读取标准投影中的页面行：忽略首行文档标识；识别页首短标题，或正文中的通用 Item/Note 编号标题。进入正文/数字表后，不将后面的无编号表格列标签当成章节标题。
3. 标题必须覆盖查询概念且匹配比例至少一半；来源章节命中两个独立查询概念时，允许其没有被问到的费用名。单个无关提问修饰词不能充当财务章节。
4. 按投影首行文档标识对相同章节 facet 选择一个代表，保留常规文档ID下跨文档比较所需的同类报表。该分组只是排序启发式，页去重与最终身份仍用真实Source；含换行或相同首行的特殊document_id会令facet近似，未据此宣称完整文档身份等价。生产未加入任何公司名、问题、答案、页码或新概念词表。

这是一项有容量代价的排序策略：最多4页可能把旧第17—20页推后，不能保证所有新问题都受益；4页是受限补充窗口，未针对目标页做参数寻优。现有已知问题集未见召回或MRR下降。章节跨行、无标题报表、超过4个章节需求及新财报布局仍有覆盖风险。

## 新增反例与修复前失败

- 真实 PDF bytes、真实 scoped Runtime/Memory，45页长叙述与1/2份证据文档竞争，覆盖 income、operations、legal 共6种组合。含表内 Income Statement 列标签、正文后 Item 编号、跨文档同类报表、scope隔离、20个不同真实Source引用、无匹配返回空。
- 同一测试6例在74提交归档上实际6 failed，exit1；修复后6例通过。新增纯标题判断7例，最终新增13例随完整289项全部通过。
- 测试名：`test_requested_sections_are_not_displaced_by_longer_narrative_pages`（6例）；`test_prose_boundary_prevents_a_table_column_from_becoming_a_source_title`（2例）；`test_initial_statement_title_retains_its_two_independent_query_concepts`；`test_numbered_section_after_prose_is_not_limited_to_the_page_title_block`；`test_document_identifier_cannot_supply_a_statement_heading`；`test_two_title_concepts_can_identify_a_statement_which_omits_the_asked_about_item`；`test_a_lone_question_framing_word_does_not_identify_the_financial_section`。
- 第一原型误将现金流对冲注释的表格列标签当成 Income Statement；原始 trace 保留在目录中，没有冒充最终结果。正文边界测试专门覆盖这个误召回来源。后续 Operations 反例先2 failed再修复。

## 固定质量对照

- 81问 baseline：正例71问、负例10问，目标101/101，宏 Recall@20=1.000000，MRR@20=1.000000，非目标返回679，负例返回0。
- 81问 candidate：正例71问、负例10问，目标101/101，宏 Recall@20=1.000000，MRR@20=1.000000，非目标返回679，负例返回0。
- 81问固定协议 SHA：`0cf137e385276c8be9e0504349cdfcbe5b78b5ac048deeded78ec7b80ac43938`。旧27问、51问补充和3问位置分别使用原协议；本轮最终实现完整跑3次/问，并另在同一 scoped Memory/head 上对照74与当前实现。全部81问前10位置相同，无目标Recall/MRR退步。这里的 holdout 是历史名称，已参与过开发，不能称盲测。
- 财报16问，同一1192页集合、相同 head、交替执行顺序：15/16 → 15/16；MRR 0.464286 → 0.464286。两版前10相同；AES物理183仍未进入20，未宣称已解决。
- 同库配对平均查询耗时 4.422s → 4.508s。每问各一次、交替先后；不是SLA或统计显著性结论。完整候选量、搜索次数、逐题排名/耗时见 `final-financial.json`、`paired-timing-final.json`、`final/`。
- 自建集标签并不完整：财报的非目标返回数量不能直接当作错误证据数量或Precision。81问语义反例与新增表格误标题反例有针对性负例检查，但正式Precision仍未知。

## 公开503页真实链路

- PDF SHA `7d8a9f3374e429c58f101319e2da8a0e601a89859e1e4f6854163dd5f8ce6b47`，完整解析并真实入库503页；最大 normalize_text 后标准投影 4951 UTF-8字节，物理页19。
- 全部503条 observation 再次提交不生成新 Memory head/version；关闭并重新打开两次，每次503页；全页正文、文档SHA、物理页码1006次精确 get 对照。
- 新建数据库/新entry身份重验人工8个必要页，两次重开均全部进入20；不是仅使用旧数据库中的排序身份。每问20个不同页且引用真实回查。见 `public503-final.json` 与 `quality-summary.json`。

## 实际验证与保护

命令、版本、耗时、退出码详见 [TEST_MATRIX.md](TEST_MATRIX.md)。最终 PDF 289 passed；acceptance 38 passed；相关回归175 passed / 16 skipped；Ruff、format、ty及git diff --check通过。Make在两个系统均缺失，使用的是等价官方pytest路径。

保护结果见 `git-final-checks.json` 和 `contract-proof.json`。本轮没有提交、推送、合并、tag或平台提测。保留HEAD及旧证据；其他worktree和保护分支未操作。

## 仍未验证及停止边界

- 官方冻结每页词项数90%—110%、证据词项Recall≥0.95、整页F1≥0.95：NOT VERIFIED。没有官方冻结参考文本，不能由自建样本或plain/layout一致性替代。
- 官方各组Recall@20≥0.70：NOT VERIFIED。没有隐藏问题/标注，本轮不能保证获50分，也不能把官方0分唯一归因于本次已修复缺陷。
- 本地候选5份PDF合计1192页，官方声明1151页。仅公开PepsiCo503页及SHA有正式公开清单确认；其余4份样本不能擅称正式文件，也不能推断41页来自解析错误。正式文件、SHA、document_id、分组映射仍缺；没有裁页凑数或修改统计。
- OceanBase专库16项、pypdf6.21.3本轮矩阵未执行；各自NOT VERIFIED。未修改依赖或安装新工具。
- 原排序前10受保护，因此16问MRR没有改善；已有AES183遗漏继续记录。新标题策略对未知排版与更大证据需求不具备普遍保证。

结论：已交付可复现的生产修复与回归证据，可交独立复审；不应将其描述为“官方全门槛已验证”或“保证提测成功”。本轮在此停止。

## 复现入口

所有执行脚本的原样副本见 `reproduction-scripts.zip`。命令以现有Windows仓库映射 `/mnt/d/OceanBase-2026/powercontext-pdf` 和已有Python环境为根。固定81问协议在 `outputs/pdf-retrieval-minimal-fix-validation/frozen-protocol-and-inputs.json`，公共PDF在官方workload原路径。

同库对照额外需要保留的本机数据库：`work/pdf-evidence-routing/financial-collection.db`、`public.db`，以及 final组JSON记录的临时数据库路径。脚本不从外部下载数据；数据库缺失时应从同一公开PDF/协议重建，重建后应两版同库执行，不能把不同随机entryID造成的tie序变化混为算法变化。

旧源码归档为 `work/verify-lf-74f4147d/src`；它来自74完整Git提交而非拼接片段。可通过Windows Git将该提交归档到一个新的空测试目录后设置baseline PYTHONPATH重跑。不要改当前HEAD或重置工作区。
