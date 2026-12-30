"""资产库：把档案、报告、词曲编结果、双方案对照、工程包统一列出并可在界面载入。"""
from __future__ import annotations

import json
import urllib.parse
from pathlib import Path

from ..config import IS_DEV, PROFILES_DIR, REPORTS_DIR, SONGS_DIR, ensure_dirs
from .profile_store import load_profile, safe_name

ROOT = Path(__file__).resolve().parents[2]


def _dl(path: Path) -> str:
    return "/download/" + urllib.parse.quote(str(path.relative_to(ROOT)).replace("\\", "/"))


def _stem_parts(path: Path) -> tuple[str, str]:
    stem = path.stem
    for suffix in (".melody", ".variants", ".arrangement", ".lyrics", ".aligned", ".yue2_api", ".as_is", ".optimized"):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    if "-" in stem:
        singer, title = stem.split("-", 1)
        return singer, title
    return stem, stem


def list_assets() -> dict:
    ensure_dirs()
    profiles = []
    for p in sorted(PROFILES_DIR.glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        a = data.get("analysis") or {}
        profiles.append({
            "id": p.stem,
            "singer": data.get("singer") or p.stem,
            "mode": data.get("mode"),
            "created_at": data.get("created_at"),
            "comfortable_range": a.get("comfortable_range"),
            "usable_range": a.get("usable_range"),
            "passaggio": (a.get("passaggio") or {}).get("name"),
            "keys": [k["key"] for k in (a.get("recommended_keys") or [])[:3]],
            "coaching": (REPORTS_DIR / f"{safe_name(p.stem)}-演唱提升方案.md").is_file(),
        })

    songs_map: dict[str, dict] = {}
    for p in sorted(SONGS_DIR.iterdir()):
        if not p.is_file():
            continue
        singer, title = _stem_parts(p)
        if title.endswith("_工程包") or title.endswith("-工程包"):
            title = title.replace("_工程包", "").replace("-工程包", "")
        key = f"{singer}-{title}"
        item = songs_map.setdefault(key, {
            "id": key, "singer": singer, "title": title,
            "has_melody": False, "has_arrangement": False, "has_variants": False,
            "has_abc": False, "has_midi": False, "has_musicxml": False,
            "has_lyrics": False, "has_lrc": False, "zip": None,
        })
        s = p.suffix.lower()
        if p.name.endswith(".melody.json"): item["has_melody"] = True
        elif p.name.endswith(".arrangement.json"): item["has_arrangement"] = True
        elif p.name.endswith(".variants.json"): item["has_variants"] = True
        elif s == ".abc": item["has_abc"] = True
        elif s == ".mid": item["has_midi"] = True
        elif s == ".musicxml": item["has_musicxml"] = True
        elif s in (".txt", ".lyrics.txt"): item["has_lyrics"] = True
        elif s == ".lrc": item["has_lrc"] = True
        elif s == ".zip":
            item["zip"] = _dl(p)
    songs = [v for v in songs_map.values() if any(v[k] for k in ("has_melody", "has_variants", "has_abc", "zip"))]

    reports = []
    for p in sorted(REPORTS_DIR.glob("*.md")):
        reports.append({"name": p.stem, "url": _dl(p)})

    return {
        "env": "dev" if IS_DEV else "prod",
        "profiles": profiles,
        "songs": songs,
        "reports": reports,
    }


def load_asset(kind: str, name: str) -> dict:
    """按名称载入某个资产的具体内容，供前端渲染。"""
    if kind == "profile":
        p = load_profile(name)
        if not p:
            raise FileNotFoundError(f"找不到档案：{name}")
        coaching_path = REPORTS_DIR / f"{safe_name(name)}-演唱提升方案.md"
        return {
            "kind": "profile", "profile": p,
            "coaching_md": coaching_path.read_text(encoding="utf-8") if coaching_path.is_file() else None,
        }
    if kind == "song":
        singer, title = name.split("-", 1) if "-" in name else (name, name)
        base = SONGS_DIR / f"{safe_name(singer)}-{safe_name(title)}"
        out: dict = {"kind": "song", "singer": singer, "title": title}
        for key, suffix in (
            ("melody", ".melody.json"), ("arrangement", ".arrangement.json"),
            ("variants", ".variants.json"), ("lyrics", ".lyrics.txt"),
            ("lrc", ".lrc"), ("abc", ".abc"),
        ):
            p = base.with_suffix(suffix)
            if p.is_file():
                text = p.read_text(encoding="utf-8")
                out[key] = json.loads(text) if suffix.endswith(".json") else text
        if "lyrics" not in out and "lrc" in out:
            out["lyrics"] = out["lrc"]
        return out
    raise ValueError("kind 只能是 profile 或 song")
