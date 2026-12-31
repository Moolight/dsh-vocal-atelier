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
- **后端**：Python 标准库 `http.server.ThreadingHTTPServer`，零新增依赖；优先使用项目内 `.venv` 或 `VA_PYTHON` 指定的解释器。不要在代码里写死本机绝对路径或别的项目名；所有外部目录都用环境变量覆盖（如 `VA_PYTHON` / `VA_FFMPEG` / `VA_COMFY_INSTALL` / `VA_DATA_DIR`）。运行期用到的辅助脚本要么内置到项目 `scripts/`，要么明确作为可选依赖。避免在受限环境里直接 `pip install`（Windows 下 `tempfile.mkdtemp` 权限坑；必要时用 `--without-pip` + 沙箱补丁）。
- **前端**：纯静态 `index.html + styles.css + app.js + i18n.js`，零构建。所有交互 `fetch('/api/...')`。
- **桌面端**：Electron 壳（`desktop/main.js`）启动时挑空闲端口拉起 Python 后端、轮询 `/api/health`、再用 `BrowserWindow` 加载；数据目录用环境变量 `VA_DATA_DIR` 固定到 `resources/app/data`。
- **项目结构**：`backend/{analysis,creation,io,clone,...}`、`frontend/`、`scripts/`、`tests/`、`assets/`；运行期数据放 `content/` 或 `drafts/dev_data/`，但两者都应 `.gitignore`，不入库。
- 配置用环境变量：`X_ENV=dev|prod`、`X_DATA_DIR`、`X_PORT`、外部工具路径。

## 3. 开发纪律
1. **先摸环境再开工**：盘点已有项目、可用 venv/模型/工具；只读探测，不擅改外部目录。
2. **列计划再执行**：用 todo 跟踪；每完成一块立即自测。
3. **先写失败测试再修**：合成样例测算法（如已知频率验证 F0 误差 <20 音分）；每轮功能后跑全量回归。
4. **数字口径一致**：生成、预算、导出、界面读同一套计算函数；避免多处重复实现。
5. **不删除用户文件**：弃用物移到 `trash/`；构建产物可覆盖。

## 4. 数据与界面必须闭环
- 任何后台能生成的东西（分析档案、报告、作品、方案、导出包）必须出现在界面「资产库」：可列出、可一键载入工作区、可下载。
- 本地测试用的「示例工程 / 一键导入」只能存在于本地数据目录，不能打包进公开发布版；公开版默认空状态。清理掉硬编码示例入口后，要用通用逻辑保留本地体验：记住上次打开的档案/作品，若只有一个档案则打开时自动载入它（不要在代码里写死某个人名）。
- 列表条目要归并同源文件（如 `.zip`/`.abc`/`.mid` 属于同一作品），不要裂成多条。

## 5. 环境与外部配置
- 做「环境自检 + 按需下载」：检测运行依赖、ffmpeg、Whisper 模型、本机模型权重、插件节点。
- 下载物只落本项目 `.cache/` 并 `.gitignore`；下载走镜像（如 `hf-mirror.com`）带浏览器 UA、重试、`.ready` 完成标记；半下载不得判定就绪。
- 镜像缺文件时可复用本机已有同款文件（如 Whisper `vocabulary.txt` 多语言通用）。
- 外部目录只读检测；不在代码里硬改用户环境。
- **ComfyUI 模型检测优先走运行中 API，不读本机路径**：`GET /models/checkpoints`、`GET /models/audio_encoders` 取可用文件，`GET /object_info` 取节点；`/models/tts` 不列子目录，Spark-TTS 这类按节点存在 + 可选 `VA_COMFY_INSTALL` 文件系统兜底判断。只删硬编码路径不补 API 检测，会把本机已有的模型误报成 0/4。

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
- 打包：复制 electron dist → 改名 exe → `resources/app` 放 package.json/main.js 与应用文件（backend/frontend/assets/scripts/align/VERSION 等）→ 删除 `default_app.asar` → zip。
- **公开发布版不要复制 `content/` 或任何示例数据**：`resources/app/data` 只放空目录/占位；先检查包内无个人文件名（如 `personal_files=0`）。如果后端运行期需要 `scripts/align/` 这类辅助脚本，务必一起打包，否则只是源码能跑、安装包报错。
- 便携数据放 `resources/app/data`，避免外部绝对路径；`main.js` 用 `VA_DATA_DIR` 传给后端。Python 解释器查找顺序：`VA_PYTHON` → `APP_ROOT/runtime/python.exe` → 相对项目 `.venv` → `python`，不要写死用户目录。
- 更新发布包：`gh release delete-asset <tag> <name> -y` 后重新 `gh release upload`，再核对资产大小；同一版本可覆盖资产，但功能变更应升版本号。
- 若系统全局有 `ELECTRON_RUN_AS_NODE`，用户双击不受影响，但测试时要在子进程环境里清掉。

## 11. 版本管理与仓库
- 私有仓库通过 `gh repo create --private`；SSH 推送被沙箱拦时改 `gh api` Git Data API 单提交推送。
- **公开/开源前必须做隐私清理**：`content/`、`drafts/`、`memory/`、`.cache/`、API Key、音频、模型权重全部 `.gitignore` 并从索引移除；全仓库 `git grep` 检查 `D:\`、`/Users/`、其他项目名、个人姓名等。把 `git ls-files` 当白名单逐项确认。
- **旧提交会残留**：即使给 main 强推了一个干净的单提交，旧的未引用提交仍可能按 SHA 访问。最稳妥的公开方式是：把旧私有仓库改名为 `<name>-private` 归档（保持 private），再新建同名公开仓库，只推干净孤儿提交；不要把旧仓库直接改 public。
- 用 `gh api` 做孤儿提交时不要带 `base_tree`/`parents`，`PATCH refs/heads/main {sha, force:true}`；推送脚本里 `gh repo view` 要在 `Set-Location` 到项目目录之后再执行，否则推断不到仓库。
- `git ls-files` 对中文路径会八进制转义，脚本用 `git -c core.quotePath=false ls-files`。
- `.gitignore` 排除：`.cache/`、模型权重、音频、个人档案、`dist/`、`desktop/node_modules/`、`drafts/*cache`、`trash/`。
- 工作日志写 `memory/工作日志.md`；项目复盘写 `memory/<日期>-<项目>.md`。
  （这些记录默认只在本地，仓库里应忽略 `memory/`。）

## 12. 用户沟通
- 先结论、再证据、再下一步。
- 用户指出问题时先认具体根因，再给修复与验证；不要泛泛道歉。
- 说明「哪些是离线够用、哪些需要外部增强」时给逐项表，不夸大。
- 新增可见能力后提醒刷新页面；服务端口变化要说明。
- 版本发布时给出产物路径、大小、启动方式、依赖与已知边界。

## 13. 新应用启动清单
1. 明确用户是谁（专业/零基础）、核心闭环、隐私边界。
2. 建目录骨架与配置；写 `PRODUCT_SPEC.md`、`PLANS.md`（本机环境审计若含绝对路径，只放本地不入库）。
3. 实现最小可测核心 + 合成样例测试。
4. 接 HTTP 接口与静态界面；做资产库；示例导入只用于本地开发数据，公开版保持空状态。
5. 加环境自检/下载、Agent 配置、分部件工作台、主题/i18n/移动端/懒人模式。
6. 跑全量回归 + HTTP 冒烟 + DOM 检查。
7. 写 CHANGELOG/VERSION，打干净桌面包，私有/公开仓库推送，复盘并沉淀技能。

## 14. 有限开源与公开发布（新增）
- “有限开源”= 公开代码/文档/构建脚本，不公开个人数据、音频、模型权重、Key。README 要有一段「开源范围」写清楚。
- 发布前清理硬编码 demo 文案和人名（前端、i18n、后端提示、README、CHANGELOG 都要 grep），否则清完数据仍会暴露。
- 清完硬编码路径后，本地功能要逐项回归：特别检查原来依赖外部项目的脚本是否已内置；原来依赖外部目录的工具检测是否改为 API/环境变量；本地已有数据是否能照常载入。
- 公开仓库用匿名访问验证仓库页/发布页/下载直链；`Invoke-WebRequest` 可能因 TLS 报错，改用 Python `urllib` 验证。Release 资产用 `gh release view --json assets` 核对名称与字节数。
- GitHub Pages 不是必需：开启后若持续 `errored`/404，直接关闭 Pages 并移除死链；用仓库页 + Release 页 + 可下载的分享包替代，不要把死链发给用户。

## 15. 分享物料（朋友圈 / QQ空间 / 落地页）
- 用脚本生成，可复现：`scripts/make_share.py` 产出文案 Markdown、1080×1440 朋友圈海报、1080×1080 QQ空间海报、仓库/发布页二维码、独立落地页 HTML；打包成 `share-kit.zip` 挂到 Release。
- 海报用 Pillow 画：深色渐变 + 网格 + 功能卡片 + 二维码；检查文字是否截断、二维码是否带标签（仓库 / 发布页下载）。中文字体用系统 `msyh.ttc/msyhbd.ttc`。
- 二维码：`qrcode` 库装不上时（受限 pip 临时目录权限），可用在线二维码 API（如 api.qrserver.com / quickchart.io/qr）生成 PNG 再嵌入；二维码内容用公开仓库/发布页 URL。
- 文案至少准备三版：朋友圈短版、朋友圈功能清单版、QQ空间长版；每版都带仓库链接、发布页链接、直接下载链接，并说明“只公开代码，不含任何个人数据/模型”。

## 16. 大数据图表与时间轴（新增）
-  symptom：整段档案一次塞给 Canvas（几千点 + 全量 JSON）导致切换/缩放/主题变化卡顿。
- 做法：**后端分层返回**——`GET /api/chart/data?singer&start&span` 同时给「全曲概览（自适应桶，≤600 点）」和「当前窗口细化（约 120ms 桶，≤400 点）」，并附窗口统计；**前端按窗口渲染**，不需要整份数据。
- 交互：全曲/60s/30s/10s 档位 + 可拖拽滑块 + 缩略导航条（点击/拖拽定位）；滑块 input 做 90ms 节流，窗口结果按 `(singer,start,span)` 缓存；加载时加淡入过渡（`.loading` opacity）与状态徽章。
- 重绘瘦身：resize / 主题切换只重绘 canvas，不再调用 `renderReport()` 全量刷新 DOM；用 `requestAnimationFrame`/防抖避免重复请求；canvas 按 devicePixelRatio 设置一次即可。
- 包络画法：用 `lo/hi` 画半透明带 + `midi` 画中位线，比单线更诚实（能看出抖动范围）。

## 17. 实时分析粒度选择（新增）
- 音频实时分析不要「逐帧示人」也不要「只等整句」：推荐三层——**≈23ms 帧级采集 → 100ms 聚合窗口即时读数 → ≈4s / 停顿换气 乐句级总结**。
- 即时读数用 **0.6s 短窗**而非 6s，否则换音后反馈滞后；稳定度、跨度、建议交给乐句级统计。
- 后端会话式接口：`start` / `feed(pcm_b64, sr)` / `status` / `stop`；feed 内复用已有 YIN 与 Agent 配置，维护滚动时间轴（20s）与乐句缓冲，静音 >0.35s 或满 4s 自动断句。
- 前端用 Web Audio `ScriptProcessorNode`（零构建、兼容性好）每 500ms 汇总 PCM16 → base64 上传，数据只在本机处理；UI 给大号当前音名 + 一句白话提示 + 滚动曲线 + 乐句卡。

## 18. 教学类应用的「示范」不是「标准音」（新增）
- 用户说「要发声示范，不是只听标准音」时：标准音（正弦波）只解决定音高，不能教气息、口型、共鸣和动作；每节课必须给**这一课怎么发声**的示范音频。
- 本地合成方案（零素材、离线）：按课型生成 WAV——气息课用带通噪声包络模拟「嘶——」；哼鸣课用低共振峰「嗯」；长音/强弱用「啊」+ 谐波/共振峰 + 包络；滑音/唇颤音用指数滑频 + 6.5Hz 振幅调制；音阶/乐句按列表逐音拼接留换气间隙。统一支持 normal/slow（1.4×）。
- 接口返回 `audio/wav` 并带 `X-Demo-Label` / `X-Demo-Ms`；前端用 `Audio` 播放，按钮显示「加载示范… / 播放中…」；懒人模式与课程详情都放「听这一课的发声示范」+「慢速示范」，标准音保留为辅助小按钮。
- **主动停止播放是硬要求**：播放中再点同一示范按钮应停止（不要重播），另给显式「■ 停止播放」按钮，切换课程/重载时自动停止并复位按钮文案；用 `Audio.onended` 清理状态与 ObjectURL。
- 音色别用纯谐波叠加（听起来像电子音）：用 Rosenberg 声门波求导 + 元音共振峰带通 + 气息噪声 + 轻微颤音/抖动/幅度微颤，并按元音区分共振峰（啊/嗯/嘶/唇颤）；这是本地合成能做到的接近人声的下限。
- 想要真人质感，别再堆合成器：用本机 TTS（如 Spark-TTS 预置声线）预生成元音样本放进 `assets/demo_voice/`，再「音节裁切 → F0 估计 → 重采样变调 → WSOLA 时长拉伸 → 包络」拼出各课示范；提供女声/男声/哼唱多音色（男声自动低八度），接口加 `voice` 参数，前端下拉选择并记忆。合成器只作素材缺失时的兜底。
- 示范音频要自测：每课生成后校验 WAV 头、采样率、时长与 RMS 非静音；不要用空音频糊弄。
