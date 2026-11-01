# PDF Retrieval 提交前验证

日期：2026-11-01。分支 `competition/source-03-pdf`。父提交 `deb1fb692f88e99eb97336f8c2847ab7952f2e65`。已审工作区源码 SHA-256 `77289806d9bab71a64b538d960b1bd403c6eb028bb9c4af9cfc9cc7bf459e4c0`，四个源码/测试文件与独立复审的快照逐字节一致。用户提供的 DeepSeek 代码结论为 **APPROVE WITH NITS**；Reviewer 没有独立复跑测试。本文件不宣称官方50分已经通过。

Git暂存按本机既有autocrlf将源码CRLF规范化为LF，提交源码SHA-256为 `2127d87b1eb64519a454c877ce1bfb01f7a83a5af14f50d7fa6854cd3830b156`。逐字节校验确认只有行尾差异；四个Python文件的AST（含位置信息）及编译结果完全一致。工作区已审源码字节未修改，冻结输入未变。VALIDATION.json保留两种源码SHA与编译等价证明。

## 本次实际执行

没有安装Docker或修改依赖。使用既有Linux x86_64/Python3.12.16/pypdf6.19.0，锁定依赖版本78/78匹配，在独立cgroup v1中限制1CPU（100000/100000微秒配额）、2GiB物理内存、512进程。测试以非root用户执行，子进程实际cgroup归属和限制均保存于VALIDATION.json。它不是官方Docker镜像，未声称具有相同只读挂载/网络隔离。

- 官方PDF acceptance原入口：**6 passed，exit0**。
- PepsiCo完整503页：解析、全部入库、整批重复提交、两次Runtime关闭重开、1006次逐页精确get回查均通过；两次重开后公开5问各返回20条不同页面citation。
- 同一1192页公开PDF自建财报16问：**16/16目标命中，MRR@20=0.4925595238**，同一Memory head，目标排名与被审候选一致。这不是官方gold指标。
- 本次所有受限测试的累计内存峰值：**172.05 MiB**，限制为2048MiB。各命令、耗时、退出码、CPU节流统计及实际资源证明见VALIDATION.json。源码前后SHA保持一致。

## 复用的同源码验证

此前同一源码SHA在pypdf6.19.0、6.21.3下各585通过/16专用数据库项目跳过；CSV/Pi/PDF组合acceptance各38通过，其中Pi用既有LF镜像。原Pi路径各1失败/14通过，失败为冻结原始输入CRLF/SHA，未修改冻结数据。81问101/101目标命中，10个负例为空；Ruff、format、ty和git diff --check通过。本次没有无理由重跑整套585项，完整原始证据保存在本worktree的outputs/pdf-review-closure2。

## 提交范围与限制

产品只修改pdf_pages.py，加入三个产品回归测试文件；保留原解析器、Source身份、固定投影、公共接口、Runtime和Memory行为。没有修改官方题面、测试、gold、依赖、Schema、main或其他赛题/整合分支。历史未跟踪报告保留，未混入本提交。

官方正式1151页清单/映射、每页冻结词项、F1、证据词Recall及隐藏Recall@20未验证，不保证官方分数。长ID单页投影边界和whole-scope snapshot成本的取舍仍按已审报告披露，未为通过本地测试而继续调词或改变排序。本次不执行平台提测。
