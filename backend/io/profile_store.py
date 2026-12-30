"""歌手声域档案与工程文件存取。"""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..config import PROFILES_DIR, REPORTS_DIR, SONGS_DIR, ensure_dirs


def safe_name(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name.strip())
    return cleaned[:60] or "未命名"


def save_profile(singer: str, profile: dict) -> Path:
    ensure_dirs()
    path = PROFILES_DIR / f"{safe_name(singer)}.json"
    path.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_profile(singer: str) -> dict | None:
    path = PROFILES_DIR / f"{safe_name(singer)}.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def list_profiles() -> list[str]:
    ensure_dirs()
    return sorted(p.stem for p in PROFILES_DIR.glob("*.json"))


def save_report(singer: str, report: dict) -> Path:
    ensure_dirs()
    path = REPORTS_DIR / f"{safe_name(singer)}-声域报告.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def save_song_text(singer: str, title: str, ext: str, content: str) -> Path:
    ensure_dirs()
    path = SONGS_DIR / f"{safe_name(singer)}-{safe_name(title)}.{ext.lstrip('.')}"
    path.write_text(content, encoding="utf-8")
    return path
