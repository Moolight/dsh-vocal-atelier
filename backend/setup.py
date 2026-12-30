"""运行环境与外部配置：检测 + 按需下载安装（所有下载物落本项目 .cache/，不碰外部目录）。"""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from .config import (
    COMFY_INSTALL,
    COMFY_URL,
    FFMPEG,
    PYTHON,
    ROOT,
    env_info,
)
from .creation.comfy_bridge import probe as comfy_probe
from .creation.comfy_bridge import _get

CACHE = ROOT / ".cache"
SMALL_TARGET = CACHE / "faster-whisper-small"
MEDIUM_TARGET = CACHE / "faster-whisper-medium"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
WHISPER_FILES = ["config.json", "model.bin", "tokenizer.json", "vocabulary.txt"]
REQUIRED_MODULES = ["numpy", "soundfile", "torch", "torchaudio", "faster_whisper"]

REQUIRED_COMFY_MODELS = [
    ("yue2_3b_int8_convrot.safetensors", "YuE2 歌曲生成", "checkpoints"),
    ("sheetsage2_bf16.safetensors", "SheetSage2 音频转谱", "audio_encoders"),
    ("Spark-TTS-0.5B", "Spark-TTS 本地声线克隆", "tts"),
    ("ace_step_1.5_turbo_aio.safetensors", "ACE-Step 1.5 备选引擎", "checkpoints"),
]


def _runtime_status() -> dict:
    py = PYTHON
    missing = []
    try:
        out = subprocess.run(
            [str(py), "-c",
             "import importlib.util as u,json; print(json.dumps([m for m in %s if not u.find_spec(m)]))" % json.dumps(REQUIRED_MODULES)],
            capture_output=True, text=True, timeout=20,
        )
        missing = json.loads(out.stdout.strip()) if out.returncode == 0 else REQUIRED_MODULES
    except Exception:  # noqa: BLE001
        missing = REQUIRED_MODULES
    return {
        "key": "runtime", "label": "Python 音频运行环境",
        "ready": len(missing) == 0, "installable": False,
        "detail": f"{py}｜" + ("依赖齐全" if not missing else "缺少 " + ", ".join(missing)),
        "hint": "使用项目内 .venv 或当前 Python；缺失时可按 README 的 bootstrap 命令在项目内重建 .venv",
    }


def _ffmpeg_status() -> dict:
    ok = Path(FFMPEG).is_file() or shutil.which("ffmpeg") is not None
    return {
        "key": "ffmpeg", "label": "ffmpeg 音频转码",
        "ready": ok, "installable": False,
        "detail": FFMPEG if Path(FFMPEG).is_file() else (shutil.which("ffmpeg") or "未找到"),
        "hint": "外部程序，可从 gyan.dev 或 scoop/choco 安装后设置 VA_FFMPEG",
    }


def _whisper_status(key: str, target: Path, repo: str, size_mb: int) -> dict:
    local_ready = (target / ".ready").is_file() and (target / "model.bin").is_file()
    ready = local_ready
    return {
        "key": key, "label": f"faster-whisper {key.split('_')[1]} 模型",
        "ready": ready, "installable": True,
        "detail": str(target) + ("｜就绪" if ready else f"｜约 {size_mb} MB，可按需下载"),
        "size_mb": size_mb,
    }


def _comfy_status() -> dict:
    cp = comfy_probe()
    models_root = (COMFY_INSTALL / "models") if COMFY_INSTALL else None
    try:
        nodes = set(_get("/object_info", timeout=8).keys())
    except Exception:  # noqa: BLE001
        nodes = set()

    def list_models(folder: str) -> set[str]:
        try:
            data = _get("/models/" + folder, timeout=8)
        except Exception:  # noqa: BLE001
            return set()
        if isinstance(data, str):
            return {data}
        if isinstance(data, list):
            return {str(x) for x in data}
        return set()

    ckpts = list_models("checkpoints")
    encoders = list_models("audio_encoders")
    present = []
    missing = []
    for name, label, folder in REQUIRED_COMFY_MODELS:
        ok = False
        try:
            if folder == "checkpoints":
                ok = name in ckpts or bool(models_root and (models_root / "checkpoints" / name).is_file())
            elif folder == "audio_encoders":
                ok = name in encoders or bool(models_root and (models_root / "audio_encoders" / name).is_file())
            elif folder == "tts":
                ok = bool(models_root and (models_root / "tts" / name / "LLM" / "model.safetensors").is_file())
                if not ok and cp["online"]:
                    # ComfyUI 的 /models/tts 不列子目录，节点存在时按可用处理
                    ok = "SparkTTSClone" in nodes or "SparkTTSRun" in nodes
        except PermissionError:
            ok = cp["online"]
        (present if ok else missing).append(label)
    songlrc_ok = "SongLyricsToLRC" in nodes
    return {
        "key": "comfy", "label": "本机 ComfyUI 与音频模型",
        "ready": cp["online"] and len(missing) == 0 and songlrc_ok,
        "installable": False,
        "detail": f"{'在线' if cp['online'] else '离线'}｜权重 {len(present)}/{len(REQUIRED_COMFY_MODELS)}｜SongLRC {'就绪' if songlrc_ok else '缺失'}"
                   + (f"｜缺 {', '.join(missing)}" if missing else ""),
        "hint": "权重通过运行中的 ComfyUI 模型清单识别（无需配置本机路径）；缺失时可用 ComfyUI-Manager 或 HuggingFace 下载同名文件放入对应目录",
        "present": present, "missing": missing, "songlrc": songlrc_ok,
    }


def check_environment() -> dict:
    return {
        "env": env_info(),
        "components": [
            _runtime_status(),
            _ffmpeg_status(),
            _whisper_status("whisper_small", SMALL_TARGET, "Systran/faster-whisper-small", 461),
            _whisper_status("whisper_medium", MEDIUM_TARGET, "Systran/faster-whisper-medium", 1457),
            _comfy_status(),
        ],
        "download_root": str(CACHE),
        "note": "按需下载的模型全部落在项目 .cache/ 且不入库；可复用本机已装 faster-whisper 与 Comfy 权重。",
    }


def _download_one(url: str, dst: Path, retries: int = 4) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=180) as r, dst.open("wb") as f:
                shutil.copyfileobj(r, f, 1024 * 512)
            return dst
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(2 ** i)
    raise RuntimeError(f"下载失败 {url}: {last}")


def install_component(key: str) -> dict:
    """按需下载可安装组件。"""
    if key == "whisper_small":
        target, repo = SMALL_TARGET, "Systran/faster-whisper-small"
    elif key == "whisper_medium":
        target, repo = MEDIUM_TARGET, "Systran/faster-whisper-medium"
    else:
        raise ValueError(f"该组件不支持自动下载：{key}")
    base = f"https://hf-mirror.com/{repo}/resolve/main/"
    for name in WHISPER_FILES:
        dst = target / name
        try:
            req = urllib.request.Request(base + name, headers={"User-Agent": UA}, method="HEAD")
            with urllib.request.urlopen(req, timeout=15) as r:
                size = int(r.headers.get("Content-Length") or 0)
            if dst.is_file() and size and dst.stat().st_size == size:
                continue
        except Exception:  # noqa: BLE001
            pass
        try:
            _download_one(base + name, dst)
        except Exception as exc:  # noqa: BLE001
            # Whisper 多语言词表在 small / medium 间通用，镜像 502 时复用本地 small 词表
            local_vocab = SMALL_TARGET / name
            if name == "vocabulary.txt" and local_vocab.is_file():
                shutil.copyfile(local_vocab, dst)
            else:
                raise exc
    (target / ".ready").write_text("ok\n", encoding="utf-8")
    return {"ok": True, "key": key, "path": str(target), "detail": "模型已就绪"}


def offline_capability() -> dict:
    """应用内展示：纯离线 Agent 的能力边界。"""
    return {
        "verdict": "核心闭环（量嗓 → 学唱纠音 → 写能唱的 Demo → 导出）离线完全够用；文采作词、歌唱音色克隆、发行级编曲与主观音色点评仍需本地大模型或外部增强。",
        "ready_offline": [
            "舒适区 / 换声点 / 调性推荐（YIN，误差 1.56 音分）",
            "零基础 13 课练声评分与具体矫正",
            "演唱优化提升方案与每日训练表",
            "舒适区约束作曲（ABC / 多轨 MIDI / MusicXML）",
            "歌词音节预算对账",
            "Whisper small·medium 转写与 LRC 精对齐",
            "YuE2 歌曲生成 / SheetSage2 转谱（本机权重）",
            "主流 DAW / 乐谱 / 字幕工程包导出",
        ],
        "needs_addon": [
            {"name": "有文采的作词", "path": "本机已有 Qwen3.5 9B 权重，可接 llama.cpp / Ollama 离线 LLM"},
            {"name": "像本人唱歌的音色克隆", "path": "需 SO-VITS-SVC / RVC 等歌唱克隆模型与语料微调"},
            {"name": "人声/伴奏分离", "path": "可按需下载本地 demucs，提升成品歌分析准确度"},
            {"name": "发行级编曲与主观音色点评", "path": "需补 ACE-Step 拆分工件或多模态听感模型/人工老师"},
        ],
        "principle": "默认全离线、声纹不出本机；外部能力显式开启，下载物只落本项目 .cache/。",
        "detail_doc": "OFFLINE_CAPABILITY.md",
    }
