"""路径与环境配置。支持 dev / prod 分离，互不污染数据。"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

ENV = os.environ.get("VA_ENV", "prod").strip().lower()
IS_DEV = ENV == "dev"

ROOT = Path(__file__).resolve().parent.parent
try:
    VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
except Exception:  # noqa: BLE001
    VERSION = "1.0.0"
# 两套环境各自独立的数据根目录：档案、报告、作品均分开存放
DEV_DATA = ROOT / "drafts" / "dev_data"
PROD_DATA = ROOT / "content"
DATA = Path(os.environ["VA_DATA_DIR"]) if os.environ.get("VA_DATA_DIR") else (DEV_DATA if IS_DEV else PROD_DATA)
CONTENT = DATA  # 兼容旧引用

PROFILES_DIR = DATA / "profiles"
REPORTS_DIR = DATA / "reports"
SONGS_DIR = DATA / "songs"
SETTINGS_DIR = DATA / "settings"
ASSETS = ROOT / "assets"
PRESETS_DIR = ASSETS / "style_presets"
MEMORY_DIR = ROOT / "memory"
ALIGN_DIR = ROOT / "scripts" / "align"
WHISPER_SMALL = ROOT / ".cache" / "faster-whisper-small"
WHISPER_MEDIUM = ROOT / ".cache" / "faster-whisper-medium"
PYTHON = Path(sys.executable)

COMFY_URL = os.environ.get("VA_COMFY_URL", "http://127.0.0.1:8188")
_comfy_install = os.environ.get("VA_COMFY_INSTALL", "").strip()
COMFY_INSTALL = Path(_comfy_install) if _comfy_install else None
_comfy_shared = os.environ.get("VA_COMFY_SHARED", "").strip()
COMFY_SHARED = Path(_comfy_shared) if _comfy_shared else None
FFMPEG = os.environ.get("VA_FFMPEG", "").strip() or shutil.which("ffmpeg") or "ffmpeg"

HOST = os.environ.get("VA_HOST", "127.0.0.1")
PORT = int(os.environ.get("VA_PORT", "8770" if IS_DEV else "8767"))

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
MIDI_MIN = 36  # C2
MIDI_MAX = 84  # C6


def ensure_dirs() -> None:
    for d in (PROFILES_DIR, REPORTS_DIR, SONGS_DIR, SETTINGS_DIR, PRESETS_DIR, MEMORY_DIR):
        d.mkdir(parents=True, exist_ok=True)


def env_info() -> dict:
    return {
        "env": ENV,
        "version": VERSION,
        "is_dev": IS_DEV,
        "data_dir": str(DATA),
        "port": PORT,
        "host": HOST,
        "profiles_dir": str(PROFILES_DIR),
        "reports_dir": str(REPORTS_DIR),
        "songs_dir": str(SONGS_DIR),
        "settings_dir": str(SETTINGS_DIR),
    }
