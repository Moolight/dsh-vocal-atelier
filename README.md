# 声域工坊 · Vocal Atelier

量出你嗓子真正舒服的音区，再让作曲、编曲、作词、歌手克隆都围着它转。面向音乐制作外行的本地优先工具。

> 在线预览与分享页：https://moolight.github.io/dsh-vocal-atelier/ ｜ 桌面版下载：https://github.com/Moolight/dsh-vocal-atelier/releases/tag/v1.4.0
>
> 有限开源范围：只公开程序源码、文档与构建脚本；任何人的声域档案、录音、报告、API Key、本地模型权重与生成音频都不入库。

## 桌面端（v1.4.0）

```powershell
.\scripts\build_desktop.ps1
```

产物在 `dist/`：`VocalAtelier-<version>-win-x64/`（双击 `VocalAtelier.exe`）和同名 ZIP。桌面端由 Electron 壳启动本地 Python 后端，数据保存在 `resources/app/data/`，不写系统盘。**发布版不内置任何歌手档案、录音或示例数据**，首次打开为空状态。

依赖：本机 Python 音频环境（可用环境变量 `VA_PYTHON` 指定解释器）与 ffmpeg；可选的 ComfyUI（默认 `http://127.0.0.1:8188`，用 `VA_COMFY_URL` 覆盖）。

## 快速开始

```powershell
.\scripts\run.ps1
```

浏览器打开 `http://127.0.0.1:8767`（端口可用 `VA_PORT` 覆盖）。首次使用可运行 `python scripts/setup_env.py --check` 检测环境，或在界面第 6 步「设置」里按需下载模型。

### 开发环境与正式环境分离

| 环境 | 启动 | 默认端口 | 数据目录 |
|---|---|---|---|
| 正式 | `.\scripts\run.ps1` | 8767 | `content/` |
| 开发 | `.\scripts\run_dev.ps1` | 8770 | `drafts/dev_data/` |

界面右上角显示 `PROD` / `DEV` 徽章。两套环境的档案、报告、作品、设置互不覆盖。

### 资产库（第 5 步）

列出当前环境的歌手档案、已生成作品、报告与工程包，可一键载入声域报告、词曲编或双方案对照，也可直接下载工程包。接口：`/api/library`、`/api/library/load`。

### 界面

- **5 套主题**：深墨蓝 / 月白 / 暮色紫 / 燕麦 / 青瓷。
- **中英双语**：右上角切换。
- **演唱提升方案**：换声区、音准、气息、选曲、护嗓建议与每天 15 分钟训练表。
- **原样 vs 优化双方案**：给出越界音符数与换声点长音风险对照。

## 主要能力

- **零基础练声**：13 课四级路径，听标准音、录一段跟唱，得到音准偏差、抖动、断音、气息连续性与具体矫正建议。
- **声域采样与报告**：简单/深度采样，半音热力图、换声点、推荐调性与移调建议。
- **词曲编分部件工作台**：作曲（旋律）、作词、编曲、演唱各自独立重生成；支持全新创作、原伴奏·改词、原伴奏·重唱（能力边界在界面明示）。
- **作词与音节预算**：按旋律每段音符位生成并强制对账 75%–105%。
- **可选大模型**：设置页可启用本地 Qwen（按设备推荐 0.5B/3B/7B/14B，按需下载）或 OpenAI 兼容 API，显示 token 用量与余额；未配置时回退离线模板。
- **导出**：多轨 MIDI、MusicXML、ABC、WAV/FLAC/MP3/OGG/M4A、LRC/SRT/TXT、Reaper RPP、声域档案 CSV/JSON、ZIP 工程包。
- **可选外部能力**：Whisper 转写与 LRC 精对齐、本机 ComfyUI 的 YuE2/SheetSage2/Spark-TTS 工作流桥接。

## 目录约定

| 目录 | 放什么 |
|---|---|
| `backend/analysis` | 基频提取、舒适区判定、采样协议、歌词对齐 |
| `backend/creation` | 作曲、作词、编曲、分部件工作台、Comfy 桥接 |
| `backend/clone` | 歌手克隆适配器 |
| `backend/io` | 音频读写、声域档案存取、主流软件工程导出、资产库 |
| `backend/training` | 零基础练声课程与矫正 |
| `frontend` | 静态网页界面 |
| `content` / `drafts/dev_data` | 运行期个人数据（不入库） |
| `assets/style_presets` | 编曲风格预设 |
| `scripts` | 启动、环境检测、打包与对齐辅助脚本 |

## 环境变量

| 变量 | 作用 |
|---|---|
| `VA_ENV` | `prod` 或 `dev` |
| `VA_DATA_DIR` | 覆盖数据根目录 |
| `VA_PORT` / `VA_HOST` | 监听端口与地址 |
| `VA_PYTHON` | 指定 Python 解释器 |
| `VA_FFMPEG` | 指定 ffmpeg 可执行文件 |
| `VA_COMFY_URL` | ComfyUI 地址，默认 `http://127.0.0.1:8188` |
| `VA_COMFY_INSTALL` | ComfyUI 安装目录（用于检测本地权重与 SongLRC 节点） |
| `VA_LAN` / `VA_LAN_PORT` | 局域网访问开关与端口 |

## 歌词精对齐

- ComfyUI 的 SongLRC 节点：界面第 4 步可构造工作流。
- Whisper：项目内 `scripts/align/` 提供转写与单调 DP 对齐脚本；模型可用 `python scripts/fetch_optional_models.py --model whisper-medium` 按需下载到 `.cache/`。
- 需要 faster-whisper、pypinyin 等依赖，见 `requirements.txt`。

## 移动端与桌面端分离

- 右上角可切换「桌面 / 移动」，窄屏自动进入移动模式。
- 移动端底部四宫格导航，聚焦采样、报告、提升方案与资产下载；词曲编、克隆与高级配置在「更多」中切到完整视图。
- **局域网访问**：设置页开启后，在 `0.0.0.0` 的另一端口监听（默认本机端口 +1），同 Wi‑Fi 设备用浏览器访问。无密码，请只在可信网络使用；首次打不开检查防火墙。接口：`/api/lan/status`、`/api/lan/toggle`。

## 许可

MIT License。
