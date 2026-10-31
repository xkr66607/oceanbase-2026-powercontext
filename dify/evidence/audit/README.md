# audit/ 快照说明

本目录下的两份文件是 **2026-10-31 11:20 抓取的整改前快照**（8 节点版本）：

| 文件 | 内容 |
| --- | --- |
| `online_draft.json` | 整改前线上草稿的 `graph`（8 节点 / 8 边） |
| `online_published.yml` | 整改前线上已发布版的 DSL 导出 |

**它们不代表当前交付物。** 当前交付物是 `../../dsl/npc-tavern.yml`（9 节点 / 9 边，v10-grounded）。

保留原因：`FINAL_AUDIT.md` 第 2/3 节的字节数、MD5、节点列表都引用这两份快照；
把它们删掉，审计报告就失去了可复核的原始材料。

整改后的最终状态另存于 VM：
`/home/xkr/services/dify/evidence/backups/npc-final-v10-20261031T040641Z.json`
（含 draft graph + published YAML，`chmod 600`，不在仓库内，因为其中含环境相关信息）。