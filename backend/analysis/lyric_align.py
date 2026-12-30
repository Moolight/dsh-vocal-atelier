"""Whisper 转写 + SongLRC 对齐：使用项目内脚本与可选的本机 faster-whisper、ComfyUI SongLRC 节点。"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from ..config import ALIGN_DIR, COMFY_INSTALL, PYTHON, WHISPER_MEDIUM, WHISPER_SMALL
from ..creation.comfy_bridge import _get

WHISPER_SCRIPT = ALIGN_DIR / "whisper_transcribe.py"
LRC_SCRIPT = ALIGN_DIR / "build_lrc_from_whisper.py"
SMALL_MODEL = WHISPER_SMALL
MEDIUM_MODEL = WHISPER_MEDIUM
SONGLRC_DIR = (COMFY_INSTALL / "custom_nodes" / "comfyui-songlrc") if COMFY_INSTALL else None


def check_install() -> dict:
    """只读清点本机 SongLRC / Whisper 安装状态。"""
    try:
        nodes = set(_get("/object_info", timeout=8).keys())
        comfy_online = True
    except Exception:  # noqa: BLE001
        nodes = set()
        comfy_online = False
    songlrc_nodes = sorted(n for n in nodes if n.startswith(("Song", "MiniMaxLyrics")))
    py_ok = PYTHON.is_file() and WHISPER_SCRIPT.is_file() and LRC_SCRIPT.is_file()
    songlrc_dir_ok = False
    if SONGLRC_DIR:
        try:
            songlrc_dir_ok = SONGLRC_DIR.is_dir()
        except PermissionError:
            songlrc_dir_ok = False
    return {
        "songlrc": {
            "installed": songlrc_dir_ok or "SongLyricsToLRC" in nodes,
            "path": str(SONGLRC_DIR) if SONGLRC_DIR else "",
            "comfy_online": comfy_online,
            "nodes": songlrc_nodes,
            "core_nodes_ok": {"SongLyricsToLRC", "SongFilename", "SongSaveMatchingLRC"}.issubset(nodes),
        },
        "whisper": {
            "installed": py_ok and WHISPER_SCRIPT.is_file() and SMALL_MODEL.is_dir(),
            "runtime": str(PYTHON),
            "small_model": str(SMALL_MODEL),
            "small_ready": SMALL_MODEL.is_dir() and (SMALL_MODEL / "model.bin").is_file(),
            "medium_ready": MEDIUM_MODEL.is_dir(),
            "no_vad_required": True,
        },
    }


def transcribe(
    audio: str | Path,
    out_json: str | Path,
    language: str = "zh",
    model_path: str | Path | None = None,
    highpass: float = 140.0,
) -> dict:
    """调用 faster-whisper 转写，产出词级时间戳（务必 --no-vad，见踩坑记录）。"""
    if not WHISPER_SCRIPT.is_file():
        raise RuntimeError("找不到转写脚本：" + str(WHISPER_SCRIPT))
    out_json = Path(out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(PYTHON), str(WHISPER_SCRIPT), str(audio),
        "--no-vad", "--language", language,
        "--model-path", str(model_path or SMALL_MODEL),
        "--highpass", str(highpass),
        "--out", str(out_json),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not out_json.is_file():
        raise RuntimeError("Whisper 转写失败：" + (proc.stderr or proc.stdout)[-1000:])
    return json.loads(out_json.read_text(encoding="utf-8"))


def align_lrc(
    words_json: str | Path,
    lyrics_file: str | Path,
    audio: str | Path,
    out_lrc: str | Path,
    title: str = "",
    artist: str = "Vocal Atelier",
) -> Path:
    """用单调 DP + 词级细化把已知歌词对齐到 Whisper 实测时间轴。"""
    out_lrc = Path(out_lrc)
    out_lrc.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(PYTHON), str(LRC_SCRIPT),
        "--words", str(words_json), "--lyrics", str(lyrics_file),
        "--audio", str(audio), "--out", str(out_lrc),
        "--title", title, "--artist", artist,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not out_lrc.is_file():
        raise RuntimeError("LRC 对齐失败：" + (proc.stderr or proc.stdout)[-1200:])
    return out_lrc


def build_songlrc_workflow(
    lyrics: str,
    title: str,
    seconds: float,
    artist: str = "Vocal Atelier",
    language: str = "zh",
    audio_from_node: list | None = None,
) -> dict:
    """构造 ComfyUI 内 SongLRC 对齐+保存工作流。

    注意：SongSaveMatchingLRC 靠文件名前缀匹配 output 目录里的音频，
    所以 filename_prefix 必须与 SaveAudioAdvanced 逐字一致（用 SongFilename 统一提供）。
    """
    wf = {
        "1": {"class_type": "SongFilename", "inputs": {"title": title, "folder": "audio"}},
        "2": {"class_type": "SongLyricsToLRC", "inputs": {
            "lyrics": lyrics,
            "seconds": seconds,
            "title": ["1", 1],
            "artist": artist,
            "language": language,
            "prefer_alignment": True,
            "word_timing": True,
        }},
    }
    if audio_from_node:
        wf["2"]["inputs"]["audio"] = audio_from_node
        wf["3"] = {"class_type": "SongSaveMatchingLRC", "inputs": {
            "audio": audio_from_node, "lrc": ["2", 0], "filename_prefix": ["1", 0],
        }}
    return wf
