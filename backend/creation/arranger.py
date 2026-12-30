"""编曲模板与和弦展开、外部乐器轨接入。"""
from __future__ import annotations

import json
from pathlib import Path

from ..analysis.comfort import NOTE_NAMES
from ..config import PRESETS_DIR, ensure_dirs
from .composer import MAJOR, MINOR, parse_key

DEFAULT_PRESETS: dict[str, dict] = {
    "pop": {
        "label": "城市流行",
        "bpm_range": [92, 116],
        "progression_major": [0, 4, 5, 3],
        "progression_minor": [0, 5, 2, 6],
        "tracks": ["Lead Vocal", "Backing Vocal", "Piano / Keys", "Bass", "Drums", "Pad"],
        "drum": "四分底鼓 + 二四拍军鼓 + 八分闭镲",
        "mix": "人声居中靠前 -1 dB；低频 200 Hz 以下给贝斯让位；副歌加一层八度弱和声。",
        "style_tags": "city pop, clean vocal, warm keys, tight groove, modern pop mix",
    },
    "ballad": {
        "label": "钢琴抒情",
        "bpm_range": [66, 82],
        "progression_major": [0, 5, 3, 4],
        "progression_minor": [0, 2, 5, 4],
        "tracks": ["Lead Vocal", "Piano", "Strings", "Sub Bass", "Light Percussion"],
        "drum": "无鼓或轻刷，副歌进弦乐",
        "mix": "留足呼吸空间，人声混响 1.2–1.6 s，高频别太亮，突出咬字。",
        "style_tags": "intimate ballad, piano, soft strings, breathing vocal, sparse arrangement",
    },
    "folk": {
        "label": "民谣",
        "bpm_range": [78, 100],
        "progression_major": [0, 4, 5, 0],
        "progression_minor": [0, 3, 5, 0],
        "tracks": ["Lead Vocal", "Acoustic Guitar", "Bass", "Light Shaker"],
        "drum": "沙锤/拍手，不抢人声",
        "mix": "木吉他中频轻削 300 Hz，人声自然不加厚，像面对面唱。",
        "style_tags": "acoustic folk, fingerpicked guitar, warm natural vocal, organic",
    },
    "jazz": {
        "label": "爵士小调",
        "bpm_range": [88, 120],
        "progression_major": [1, 4, 0, 5],
        "progression_minor": [1, 4, 0, 0],
        "tracks": ["Lead Vocal", "Rhodes Piano", "Upright Bass", "Brushed Drums", "Horn Fill"],
        "drum": "刷鼓 swing，轻踩镲",
        "mix": "人声偏干、贴近麦克风质感，给独奏留动态余量。",
        "style_tags": "jazz vocal, rhodes, upright bass, brushed drums, swing feel",
    },
    "anime": {
        "label": "动漫燃曲",
        "bpm_range": [128, 156],
        "progression_major": [5, 3, 0, 4],
        "progression_minor": [0, 5, 3, 4],
        "tracks": ["Lead Vocal", "Layered Chorus", "Electric Guitar", "Synth Bass", "Epic Drums", "Strings"],
        "drum": "强拍底鼓 + 双踩填充 + 吊镲推进",
        "mix": "副歌人声叠三层但别顶换声点；鼓组侧链避让人声。",
        "style_tags": "anime soundtrack, energetic, epic drums, orchestral strings, layered chorus",
    },
    "ambient": {
        "label": "氛围电子",
        "bpm_range": [72, 96],
        "progression_major": [0, 3, 5, 4],
        "progression_minor": [0, 2, 5, 3],
        "tracks": ["Lead Vocal", "Airy Pad", "Sub Bass", "Texture / Field"],
        "drum": "无鼓或极简脉冲",
        "mix": "长混响 + 轻延迟，气声保留，别把底噪压太干净。",
        "style_tags": "ambient electronic, airy pads, spacious reverb, intimate breathy vocal",
    },
}


def load_presets() -> dict[str, dict]:
    ensure_dirs()
    presets = {k: dict(v) for k, v in DEFAULT_PRESETS.items()}
    for path in sorted(PRESETS_DIR.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "label" in data:
                presets[path.stem] = data
        except Exception:
            continue
    return presets


def _chord_name(root_midi: int, minor: bool) -> str:
    pc = root_midi % 12
    name = NOTE_NAMES[pc]
    if name.startswith("#"):
        name = "^" + name[0]
    return name + ("m" if minor else "")


def chord_progression(key_str: str, style: str, bars: int = 32) -> list[str]:
    parsed = parse_key(key_str)
    root, mode = parsed if parsed else (0, "major")
    scale = MAJOR if mode == "major" else MINOR
    preset = load_presets().get(style, DEFAULT_PRESETS["pop"])
    degrees = preset["progression_major" if mode == "major" else "progression_minor"]
    minor_chords = {1, 2, 5} if mode == "major" else {0, 3, 4}
    chords = []
    for i in range(bars // 4):
        deg = degrees[i % len(degrees)]
        chord_root = root + scale[deg]
        chords.append(_chord_name(chord_root, deg in minor_chords))
    return chords


def build_arrangement(
    profile: dict,
    melody: dict,
    style: str = "pop",
    external_tracks: list[str] | None = None,
) -> dict:
    presets = load_presets()
    preset = presets.get(style, DEFAULT_PRESETS["pop"])
    progression = chord_progression(melody["key"], style, bars=32)
    tracks = [{"name": t, "source": "generated", "role": "主轨" if "Vocal" in t else "伴奏"} for t in preset["tracks"]]
    for item in external_tracks or []:
        tracks.append({"name": Path(item).name, "source": "external", "role": "外部乐器/参考轨", "path": str(item)})

    analysis = profile.get("analysis", {})
    range_txt = analysis.get("comfortable_range", "未知")
    pass_txt = analysis.get("passaggio", {}).get("name", "未检出")
    style_prompt = (
        f"{preset['style_tags']}, {melody['bpm']} BPM, {melody['key']}, "
        f"lead vocal stays comfortably within {range_txt}, "
        f"avoid sustained notes around {pass_txt}, {preset['drum']}"
    )
    return {
        "style": style,
        "style_label": preset["label"],
        "key": melody["key"],
        "bpm": melody["bpm"],
        "chord_progression": progression,
        "tracks": tracks,
        "drum_pattern": preset["drum"],
        "mix_notes": preset["mix"],
        "comfort_guard": f"旋律锁定 {range_txt}，换声点 {pass_txt} 附近避让长音。",
        "style_prompt": style_prompt,
    }
