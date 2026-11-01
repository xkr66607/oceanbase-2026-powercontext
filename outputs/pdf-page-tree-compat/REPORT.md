# PDF 页树兼容性修复与验收

本轮已修复合法间接页树字段被误拒的问题，保留此前有效成果，未扩大检索或 xref 策略。本地候选已完成下列实际验证，可交独立只读复审；没有提交、推送、合并、tag或平台提测。官方得分尚未验证。

## 修改与根因

- 项目：`D:/OceanBase-2026/powercontext-pdf`，分支：`competition/source-03-pdf`。
- HEAD 保持 `9ce9617601042b29dcce1ba52a3fa4a159988586`，没有新 commit，暂存区为空。
- 本轮开始源码 SHA-256：`bade44cd9a73386777d6b5641352e7162e0f453693065fe8959cbbd2d360306a`。
- 当前源码 SHA-256：`d5a5aa048d583f9e19c15ac00a71444e674186e5126cc51338fc1b2e2591a162`。

原校验直接对尚未解析的 `/Kids`、`/Count` 检查 ArrayObject/NumberObject，导致合法 IndirectObject 被误拒。同一校验中的 `/Type` 存在相同错误，本轮也先以 native pypdf 正常读取、产品失败的字节样本确认后处理。

生产增量仅修改 `_validate_page_tree`：先调用字段值的 `get_object()`，再使用原有类型、实际叶数、重复引用、循环和深度检查。新增6行、替换删除4行，没有放宽非法类型，也没有绕过 reader 的 free/absent/generation 权威校验。

AST 比对确认只有 `_validate_page_tree` 改变。解析公开入口、Source身份/摘要/投影、search_pdf_pages、分词、融合、scope、持久化及 Runtime/Memory 代码均未改变。不再增加未经证实的严格规则。

## 修改文件与测试覆盖

本轮代码/测试变化只有三个文件：

1. `src/powercontext/sources/pdf_pages.py`：上述字段解析修复。
2. 新增 `tests/test_pdf_page_tree_indirection.py`：28个参数化字节级用例。
3. 新增 `tests/e2e/test_pdf_indirect_page_tree_roundtrip.py`：2个真实Runtime用例。

28个字节级用例包含：

- 直接值、单独间接Count、单独间接Kids、间接Type、三个字段同时间接，分别在未加密/空密码加密条件下验证。native strict先成功读取，产品需保留两页文字、一张空白页、物理顺序和完整字节SHA。
- 间接null/数字Kids、null/错误Count、缺失目标、重复Kids、坏第二页Contents、错误Type。全部仍须通过公开入口 ValueError 原子失败，并检查实际错误原因。

2个Runtime用例分别使用普通和空密码加密PDF，执行原始字节解析、Source投影、真实入库、全部重复提交、两次关闭重开、包括空白页在内的逐页精确get、实际检索和另一scope零泄露。

开始源码上的28项实际结果为 **20 failed / 8 passed，exit 1**。其中8项是真正合法输入被拒绝；另12项是损坏控制被错误的提前类型拒绝遮蔽，不把20个失败全部宣称为20个独立缺陷。修复后28项和此前结构集共 **112 passed**。

此前四份未跟踪测试没有修改或删除。本轮累计应随未来提交交付的产品/测试共7文件：1个生产文件、此前4个测试、本轮2个测试，完整清单及SHA在 `delivery-check.json`。当前6个测试仍为untracked，是待用户授权Git收尾状态，不冒充已经进入提交。

## 本轮实际验收

完整argv、cwd、环境、源码SHA、耗时和退出码见 `TEST_MATRIX.md`、`command-index.json`及原始日志。本轮主测试环境为Python3.12.16 / pypdf6.19.0，没有安装或修改依赖。

- **完整PDF专项：276 passed，exit 0。** 原246项全部保留，新增28+2项；没有删除、跳过或弱化旧测试。新Runtime中用于类型收窄的head非空断言补齐后，又独立重跑2项通过，不把重复执行相加成278项。
- **CSV、Pi、PDF组合公开acceptance：38 passed，exit 0。** CSV/PDF使用原公开资产；Pi使用从当前Git提交逐字节导出的原始LF资产隔离副本，其他生产实现仍为当前工作树。
- **Memory/Runtime相关回归：80 passed / 16 skipped，exit 0。** 16项需要专用OceanBase测试库，NOT VERIFIED；没有新增skip。
- **HTTP容量：4 passed，exit 0。** 使用已有powercontext-dev环境，同为Python3.12.16/pypdf6.19.0。
- **CSV/Pi产品回归与PDF doctest：95 passed，exit 0。**
- **503页真实全链路：exit 0。** 原始公开PDF SHA和503物理页一致，全部真实入库；全部503项重复提交不增加head；两次重开各503条，1006次逐页get精确核对正文与文档身份；公开5问每次20条不同页面citation并逐条回查。
- **五份样本扫描：exit 0，全部PASS。** 252+99+257+81+503=1192页，native与产品页数一致、无重复页引用；标准投影normalize_text均未超过8192字节，最大7660字节。扫描不是另外四份全量Memory新入库证据，真实Memory链路由503专项和新增Runtime用例单独验证。
- Ruff lint、format、ty对累计7个生产/测试文件均exit 0；git diff --check为0。初次新测试有1个Optional类型提示，已用真实head非空断言解决，未改生产行为。

### Pi换行环境的处理

没有修改原Windows冻结文件、cases.json、官方acceptance或SHA。隔离副本位于本worktree的 `work/pdf-page-tree-compat/lf-checkout/`；10个文件全部来自 `git show HEAD:<path>` 的原始字节，导出清单在 `pi-lf-checkout-manifest.json`。

38通过是**使用该LF隔离副本的组合命令**，不是声称原Windows CRLF副本已被修正。原来的失败属于checkout字节差异，本轮验证了在原Git字节条件下验收可以通过。测试代码与检查标准完全未变，没有以新哈希掩盖问题。

## 检索回归

本轮没有改变任何检索代码，仍实际重跑固定81问和财报16问；相对已独立审核的上一候选原始结果比较，不把历史基线说成本轮重跑。

- 81问目标命中 **101/101 → 101/101**，正例MRR **1.0 → 1.0**，固定自建标签非目标返回 **679 → 679**，10个负例保持零返回；无逐题Recall/MRR下降或非目标返回增加。
- 81问平均调用均4.8272，最大12；平均候选14.5062→14.5309。输入问题、目标、PDF指纹均逐项相等，未修改数据或计分方法。
- 财报16问保持 **15/16、MRR 0.464286**，每题排名完全一致，非目标返回305；使用同一1192条真实持久化集合的隔离备份、同一Memory head。AES物理183仍未命中，不为此新增词表或调参。
- 当前81问平均查询中位时间0.2968秒，财报16问平均5.4964秒；不同运行负载下的历史时间不用于宣称算法性能提高或满足官方SLA。

数据见 `verified/`、`verified-financial.json`、`quality-summary.json`、`comparison81.csv`、`financial-comparison.json`。以上均为自建代理集，不是官方Recall或Precision，81问已经用于开发，不能称盲测。

## 交付与保护

- `incremental.patch` 是本轮3文件增量；在隔离LF快照执行git apply检查、实际应用并回比通过，没有把补丁应用到真实工作树。
- `delivery-check.json` 保存包含所有untracked的完整状态、累计tracked diff统计、7文件清单、保护集合和外部ref变化。相对HEAD的生产文件统计为+382/-86，包含之前有效修改；本轮增量为+6/-4，二者不可混用。
- `manifest.json` 的文件键统一使用 `/`，同时覆盖代码和证据，避免Windows反斜杠导致WSL误报缺失。原始文件SHA和LF规范化补丁SHA分别记录。
- 1424个历史测试、报告和competition文件哈希未变；main、integration/powercontext-final、本题HEAD未变。其他活动分支的外部变化单列，不能解释成所有refs静止。
- 没有暂存、commit、push、merge、rebase、tag或官方提测。未来Git收尾须明确包含6个测试，不能只提交tracked源码diff。

## 官方门槛与停止边界

本轮已闭环被复现的合法页树误拒，已知可运行契约与回归验收通过，可进行独立只读复审。官方冻结词数、Evidence Recall、整页F1及各组Recall@20仍为 **NOT VERIFIED**，没有宣称已得到50分。

官方gold明确不分发，未读取或索取禁止资产，也不把获得gold作为继续修改的前提。1192与题面1151页差异仍缺正式文件清单依据，不猜测、不裁页或改Count凑数。压缩ObjStm内的间接Length是此前已声明的有限支持边界，本轮没有未经实验证据重写该路径。pypdf6.21.3本轮未重跑，OceanBase后端16项未执行。

本轮停止修改。独立复审应针对当前工作树和本目录证据；Git收尾及正式提测等待授权。
