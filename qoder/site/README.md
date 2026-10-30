# 项目网站（Qoder Sites）

本目录是可直接发布的静态站点：`index.html` + `assets/*.png`，没有构建步骤、没有外部 CDN 依赖。

## 在 Qoder 中发布

1. 打开 Qoder → **Sites** → **Create site**；
2. 选择本仓库的 `qoder/site` 目录作为站点根目录；
3. 框架选择 **Static / Other**，构建命令留空，输出目录填 `.`；
4. 发布后将可见范围设置为 **Anyone / 任何人可访问**（个人账号；企业版账号无法公开）；
5. 用浏览器无痕窗口打开站点，确认图片与文字正常加载；
6. 把完整 URL 填入测评平台与 `SUBMISSION.md`。

> 修改站点内容后需要再次点击「发布」才会更新线上版本。评审结束前不要暂停或删除站点。

## 站点内容清单

- [x] 项目简介与一句话定位
- [x] 解决的问题（3 个真实痛点）
- [x] 核心功能（4 个，配真实截图）
- [x] 技术架构与 seekdb / PowerContext 分工
- [x] 验证样例摘要与可核对命令
- [x] 运行方式（Docker / 本地）
- [x] 代码仓库链接
- [x] 真实运行截图（非设计稿）
- [ ] 演示视频（可选；截图已满足「视频或截图」要求）
- [ ] Qoder Sites 正式 URL（发布后回填）

## 截图来源

`assets/` 中的截图由 Playwright 驱动真实运行的应用生成（1440×980 视口，2× 缩放），不是设计稿：

| 文件 | 页面 |
| --- | --- |
| `overview.png` | 概览：继续上次 / 最近问答 / 技术状态 |
| `library.png` | 资料库：导入、清单、8 篇示例 |
| `ask.png` | 提问：证据摘要与引用 |
| `trace.png` | 检索轨迹：向量 / 全文 / RRF |
| `memory.png` | 记忆：类型分组与 artifact 引用 |
| `digest.png` | 周报：Markdown 预览 |

重新生成（需要本机 Chrome、Node，以及已载入演示数据的运行中应用）：

```bash
cd qoder
npm install playwright-core
python scripts/demo.py                          # 先准备演示数据
node scripts/screenshot.mjs                     # 输出到 site/assets/
```

## 体验入口说明

站点是静态展示页，应用本身需要本地运行（见 `docs/runbook.md`）。站点「运行」区块给出了两条最短命令；评审可按运行说明启动后访问 `http://localhost:8080` 体验完整功能。