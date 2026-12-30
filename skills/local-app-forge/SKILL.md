---
name: local-app-forge
description: "在 DeepSeek Harness 里从零构建本地优先的实用应用（Python 标准库后端 + 静态前端 + 可选 Electron 桌面端），含环境自检/按需下载、开发与正式环境分离、资产库、可配置 Agent、分部件生成、移动端适配、测试、SemVer 打包与私有仓库推送的可复用流程。用户要开发或迭代本地工具类应用时使用。"
---

# 本地应用锻造（Local App Forge）

面向在 DSH 里为个人用户从零开发/持续迭代的本地应用。适用于音乐、图像、文本、数据工具等“本地算力 + 离线优先 + 个人使用”的场景。

## 1. 交付契约
- 先给可运行的完整产物，再解释；不交“设计稿”或半成品。
- 面向非专业用户：用白话解释每个按钮的作用、哪些做不到、为什么做不到。
- 用户点名某块“没落地到应用”时，优先检查是否有「文件有、界面无入口」的问题，把内容接进界面（资产库/示例载入），而不是再写后台脚本。
- 不编造验证结果。GUI 被环境拦住就如实说，并改用可验证的路径（HTTP/单测/静态检查）。

## 2. 技术选型模板
- **后端**：Python 标准库 `http.server.ThreadingHTTPServer`，零新增依赖；优先使用项目内 `.venv` 或 `VA_PYTHON` 指定的解释器。避免在受限环境里直接 `pip install`（Windows 下 `tempfile.mkdtemp` 权限坑；必要时用 `--without-pip` + 沙箱补丁）。
- **前端**：纯静态 `index.html + styles.css + app.js + i18n.js`，零构建。所有交互 `fetch('/api/...')`。
- **桌面端**：Electron 壳（`desktop/main.js`）启动时挑空闲端口拉起 Python 后端、轮询 `/api/health`、再用 `BrowserWindow` 加载；数据目录用环境变量 `VA_DATA_DIR` 固定到 `resources/app/data`。
- **项目结构**：`backend/{analysis,creation,io,clone,...}`、`frontend/`、`scripts/`、`tests/`、`content/`（正式数据）、`drafts/dev_data/`（开发数据）、`assets/`、`memory/`、`trash/`。
- 配置用环境变量：`X_ENV=dev|prod`、`X_DATA_DIR`、`X_PORT`、外部工具路径。

## 3. 开发纪律
1. **先摸环境再开工**：盘点已有项目、可用 venv/模型/工具；只读探测，不擅改外部目录。
2. **列计划再执行**：用 todo 跟踪；每完成一块立即自测。
3. **先写失败测试再修**：合成样例测算法（如已知频率验证 F0 误差 <20 音分）；每轮功能后跑全量回归。
4. **数字口径一致**：生成、预算、导出、界面读同一套计算函数；避免多处重复实现。
5. **不删除用户文件**：弃用物移到 `trash/`；构建产物可覆盖。

## 4. 数据与界面必须闭环
- 任何后台能生成的东西（分析档案、报告、作品、方案、导出包）必须出现在界面「资产库」：可列出、可一键载入工作区、可下载。
- 提供「示例工程」一键导入（开发环境产出 → 正式环境幂等导入），界面打开即预载入示例。
- 列表条目要归并同源文件（如 `.zip`/`.abc`/`.mid` 属于同一作品），不要裂成多条。

## 5. 环境与外部配置
- 做「环境自检 + 按需下载」：检测运行依赖、ffmpeg、Whisper 模型、本机模型权重、插件节点。
- 下载物只落本项目 `.cache/` 并 `.gitignore`；下载走镜像（如 `hf-mirror.com`）带浏览器 UA、重试、`.ready` 完成标记；半下载不得判定就绪。
- 镜像缺文件时可复用本机已有同款文件（如 Whisper `vocabulary.txt` 多语言通用）。
- 外部目录只读检测；不在代码里硬改用户环境。

## 6. 可配置 Agent（避免摆设）
- 把“采样引导 Agent”和“报告分析 Agent”拆成独立配置对象，存 `settings/agents.json`。
- 参数必须真实参与计算（阈值/分位数/频率范围/敏感度/文案覆写），并在结果里留 `agent_snapshot` 便于追溯。
- 保存后下一次请求立即生效；提供恢复默认。

## 7. 分部件生成工作台（适用于任何生成式应用）
- 状态对象集中保存所有部件（如 melody/lyrics/arrangement/vocals）。
- 每个部件有独立「重新生成」按钮，只改自己，不覆盖其它部件。
- 改上游时计算下游影响并明确提示（stale 标记 + 消息），不要静默失配。
- 提供「一键生成全部」给懒人，也保留单部件精调给专业用户。
- 原素材/参考素材模式要和从零生成分开建模；能力边界（如无法把新人声叠回原伴奏）必须在界面写清，不能假装能做到。
- 状态持久化到作品文件，刷新/重开可继续。

## 8. 界面规范（简洁精致）
- 设计令牌：CSS 变量定义 5 套主题；分区主题色 `--sec`；卡片变体 `tint/glow/accent`；标题图标徽章；指标卡彩色侧条；步骤序号徽章。
- 中英双语：`i18n.js` 字典 + `data-i18n`；动态内容也要走 `t()`。
- 移动端/桌面端分离：`body[data-device]`；移动端底部导航 + 精简流程，桌面端完整工作台；触控目标 ≥44px。
- 懒人模式：默认开启的单页闭环，只保留「今日一件事 + 一键生成」；关闭回完整工作台。
- 动效克制（180–420ms），支持 `prefers-reduced-motion`。
- **CSS 陷阱**：
  - `.mobile-only{display:none}` 会被后定义的 `.mobile-nav{display:flex}` 覆盖 → 底栏类必须默认 `display:none`，移动端规则再设 `flex`。
  - 多个 `.lang-toggle` 时事件选择器要限定 `:not(.device-toggle)` 或加唯一 id，否则设备按钮误触发语言切换。
  - 懒人模式不要用 `!important` 隐藏面板却保留导航；点导航应先退出懒人模式再切页，否则“导航点不动”。
  - 卡片加 `overflow:hidden` 不影响原生 select 弹层，但注意不要在卡片内放需要溢出的自定义下拉。

## 9. 测试与验证
- 单元自测：合成输入 → 断言关键数值/结构；覆盖边界（阈值过严、空输入、同名段）。
- 端到端：文件 → 分析 → 方案 → 导出 → 接口。
- HTTP 冒烟：启动服务后 curl 关键接口与下载路由。
- 前端静态检查：`node --check` + 自写脚本比对 `$('#id')` 与 HTML `id`（动态生成的 id 放白名单）。
- CSS 括号配平检查。
- 常见数值坑：误差类评分是 `1 - part/full` 不是 `part/full`；numpy 标量/布尔转原生类型再 JSON；ABC/小节拍数必须守恒（拆分音符要补拍）；同名段落（Verse/Chorus 重复）预算按出现次序逐块匹配。
- 桌面 GUI 在无头会话会被拦截；至少验证打包目录后端 `/api/health` 与首页返回。

## 10. 桌面打包与版本
- SemVer：首个正式桌面版 1.0.0；新增兼容功能升 MINOR（如 1.1.0）；修复升 PATCH。
- `VERSION` 单一来源；`package.json`、界面页脚、`/api/env/info` 同心。
- Electron 安装：`npm install --no-save electron@<ver>` 可能因全局 `ELECTRON_RUN_AS_NODE=1` 或缓存权限不下载二进制；用项目内 `npm_config_cache`/`ELECTRON_CACHE`，再 `node install.js`。
- 打包：复制 electron dist → 改名 exe → `resources/app` 放 package.json/main.js 与应用文件（backend/frontend/assets/content/VERSION）→ 删除 `default_app.asar` → zip。
- 便携数据放 `resources/app/data`，避免外部绝对路径；`main.js` 用 `VA_DATA_DIR` 传给后端。
- 若系统全局有 `ELECTRON_RUN_AS_NODE`，用户双击不受影响，但测试时要在子进程环境里清掉。

## 11. 版本管理与私有仓库
- 私有仓库通过 `gh repo create --private`；SSH 推送被沙箱拦时改 `gh api` Git Data API 单提交推送。
- `git ls-files` 对中文路径会八进制转义，脚本用 `git -c core.quotePath=false ls-files`。
- `.gitignore` 排除：`.cache/`、模型权重、音频、个人档案、`dist/`、`desktop/node_modules/`、`drafts/*cache`、`trash/`。
- 工作日志写 `memory/工作日志.md`；项目复盘写 `memory/<日期>-<项目>.md`。

## 12. 用户沟通
- 先结论、再证据、再下一步。
- 用户指出问题时先认具体根因，再给修复与验证；不要泛泛道歉。
- 说明「哪些是离线够用、哪些需要外部增强」时给逐项表，不夸大。
- 新增可见能力后提醒刷新页面；服务端口变化要说明。
- 版本发布时给出产物路径、大小、启动方式、依赖与已知边界。

## 13. 新应用启动清单
1. 明确用户是谁（专业/零基础）、核心闭环、隐私边界。
2. 建目录骨架与配置；写 `PRODUCT_SPEC.md`、`ENV_AUDIT.md`、`PLANS.md`。
3. 实现最小可测核心 + 合成样例测试。
4. 接 HTTP 接口与静态界面；做资产库与示例导入。
5. 加环境自检/下载、Agent 配置、分部件工作台、主题/i18n/移动端/懒人模式。
6. 跑全量回归 + HTTP 冒烟 + DOM 检查。
7. 写 CHANGELOG/VERSION，打桌面包，私有仓库推送，复盘并沉淀技能。
