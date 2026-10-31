# 提交与推送范围

用户已明确授权本轮修复提交并推送至 `competition/source-03-pdf`，由用户自行进行平台提测。

基线：`74f4147d356ce5f5e58e8e205b34c65964ddf515`。

提交内容为本轮1个生产文件、2个新增测试及本目录的验证证据。`REPORT.md`、`manifest.json` 与 `git-final-checks.json` 是提交前的验证快照，其中“尚未提交/未推送”描述快照产生时的状态；本次用户授权更新了后续 Git 操作边界，不更改历史验证记录。

实际测试源码 SHA-256：`58a244672682c500f59a7187b70d7af9f695ef680746ffeac82db80fe9ca8a45`。

本地验证结果见 `TEST_MATRIX.md`。官方冻结质量与隐藏集依然 NOT VERIFIED；本次推送不是官方通过证明。最终 Commit SHA 由提交后与远端分支核对产生，不在提交自身正文中循环引用。

提交前补充执行了隔离副本中的 `uv run --offline --no-sync prek run -a`：变更文件的 lint/format 通过；Windows 全仓 ty 失败（237条诊断）。对74基线实际执行同一检查也失败，诊断消息及数量完全一致；未发现本轮新增类型诊断。原始日志见 `precommit-isolated.log`、`precommit-baseline.log`，对照见 `precommit-release.json`。Linux 下本轮变更文件的 ty 检查此前已通过。

本目录 `.gitattributes` 保留验证快照的原始 CRLF、日志空白和补丁字节；生产源码与测试仍按原仓库正常文本规则检查。
