# 独立复审入口

候选未提交，基线74f4147d356ce5f5e58e8e205b34c65964ddf515，保持当前分支。

1. 阅读 REPORT.md 与 TEST_MATRIX.md；以最终 SHA 和 final 日志为准，旧原型 trace 只是调查留证。
2. 看 candidate.patch 和 source-snapshots.zip；只改变 _rank 调用并增加两段私有章节重排，公开签名及解析/Source逻辑未改。
3. 先复核 baseline-sections-final.log 的6个真实链路失败，再看289项最终通过及公开503页逐页验证。
4. 复核公开人工必要页前后5/8→8/8、同head81问无退步、财报16问15/16与MRR不变；检查最多4个标题页对Top20尾部的代价。
5. 检查首10不变是否符合当前验收目标；默认limit=10不改善，不能误写为普遍排序提升。
6. 官方F1/证据Recall/hidden Recall、1151正式清单、OceanBase专库和本轮6.21.3仍未验证，禁止由本地全绿推断官方50分。

不授权自动提交、推送、合并或提测。请只读复审当前差异。
