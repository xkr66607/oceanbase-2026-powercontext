# 只读复审入口

当前分支 `competition/source-03-pdf`，HEAD仍为 `9ce9617601042b29dcce1ba52a3fa4a159988586`，没有新提交。待审对象是工作树，不是git show HEAD。

1. 阅读REPORT.md、TEST_MATRIX.md，按manifest.json核验当前源码SHA：`d5a5aa048d583f9e19c15ac00a71444e674186e5126cc51338fc1b2e2591a162`。
2. 本轮增量见incremental.patch；生产AST仅_validate_page_tree改变。此前全部有效成果保留，历史1424文件未改。
3. 检查字典值先解析、再验证的顺序。合法间接Count/Kids/Type、空密码加密、文字/空白页保持可读；缺失、null、错误类型、重复引用、坏Contents必须继续原子失败。
4. baseline-indirection.log为当前修改前新跑的20失败/8通过：8个合法兼容例失败，其余失败含错误原因遮蔽，不能夸大为20个独立缺陷。pdf-full.log为276通过，原246无删改；新增Runtime又在补齐head断言后复跑2项通过。
5. 三题组合acceptance实际38通过，但Pi的public资产是从同一HEAD逐字节导出的LF隔离镜像。原Windows冻结文件未变，不能把镜像通过冒充原CRLF文件被修改或修复。
6. public503.json证明503页真实入库、重复幂等、两次重开及1006次逐页get；sample-scan.json是1192页样本解析/规范化扫描，不能代替全部样本真实新入库或正式1151页验证。
7. verified/和verified-financial.json为当前源码真实重跑，quality-summary.json和两个comparison文件与上一候选固定输入对照；81问101/101、MRR1，财报16问15/16、MRR0.464286，无逐题回退。这不是官方gold成绩。
8. delivery-check.json含完整untracked状态；累计需交付7个产品/测试文件，其中6个测试尚未跟踪，是等待授权Git收尾。禁止在只读审核中暂存、提交或改文件。
9. manifest使用POSIX路径，可在Windows/WSL校验；原始与LF规范化源码哈希明确区分。完整命令、退出码、耗时和版本在command-index.json及对应日志。
10. 官方gold不分发、正式文件清单/1151页差异、隐藏质量、OceanBase16项和6.21.3验证均如实保留，不据本地通过自授50分或正式评测通过。

脚本在本worktree的work/pdf-page-tree-compat/，本目录保留.py.txt副本。复跑使用新日志名/phase，不覆盖证据；只读审核本身无需执行测试或写数据库。
