# 候选复核入口

基线C5未移动，修改留在工作区。先读FINAL_REPORT.md与TEST_MATRIX.md。

- 看candidate.patch：仅PDF模块及2个新测试文件，旧测试未删改。
- 看before-semantic/before-headers失败日志与verified-suite双版本最终日志。
- 重点审复合词分行/跨页、国家全称/比较、代词负例及金额整数/小数边界。
- 验证对象17中间偏移不能冒充7，free/absent/generation保护保持。
- 81问与16问是自建指标；官方F1/Recall、正式1151页映射仍未知。
- 8192上限未绕过；不得因此把当前状态改写为官方READY。

未授权自动推送或提测；本轮也未创建commit。
