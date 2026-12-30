"""舒适区约束作曲：生成旋律、ABC 乐谱与 MIDI。"""
from __future__ import annotations

import math
import random
import struct
from dataclasses import dataclass, field
from pathlib import Path

from ..analysis.comfort import NOTE_NAMES, note_name
from ..config import PRESETS_DIR

MAJOR = [0, 2, 4, 5, 7, 9, 11]
MINOR = [0, 2, 3, 5, 7, 8, 10]
ABC_KEY_SUFFIX = {"major": "", "minor": "m"}

SECTIONS = [
    ("Intro", 4, 0.0),
    ("Verse", 8, 0.72),
    ("Chorus", 8, 0.95),
    ("Verse", 8, 0.78),
    ("Chorus", 8, 1.0),
    ("Outro", 4, 0.6),
]


@dataclass
class ComposeRequest:
    singer: str = "默认歌手"
    title: str = "未命名作品"
    mood: str = "温柔"
    style: str = "pop"
    bpm: int = 0
    key: str = ""
    range_mode: str = "comfort"  # comfort | usable
    seed: int = 42
    external_refs: list[str] = field(default_factory=list)


def parse_key(key_str: str) -> tuple[int, str] | None:
    """把 'E 小调' / 'C major' / 'Am' 解析成 (root_pc, 'major'|'minor')。"""
    if not key_str:
        return None
    s = key_str.strip().lower()
    mode = "minor" if ("小调" in s or "minor" in s or s.endswith("m")) else "major"
    for name, pc in reversed(list(zip(NOTE_NAMES, range(12)))):
        token = name.lower()
        if s.startswith(token):
            return pc, mode
    return None


def choose_key(profile: dict, req: ComposeRequest) -> tuple[int, str]:
    parsed = parse_key(req.key)
    if parsed:
        return parsed
    recs = profile.get("analysis", {}).get("recommended_keys") or []
    for rec in recs:
        p = parse_key(rec.get("key", ""))
        if p:
            return p
    return (0, "major")


def _abc_pitch(midi: int) -> str:
    name = NOTE_NAMES[midi % 12]
    octave = midi // 12 - 1
    # 用升号等价，避免双符号
    if name.startswith("#"):
        base = "^" + name[0]
    else:
        base = name
    if octave >= 5:
        return base.lower() + ("'" * (octave - 5))
    if octave <= 3:
        return base + ("," * (4 - octave))
    return base


def _abc_key(root: int, mode: str) -> str:
    name = NOTE_NAMES[root]
    if name.startswith("#"):
        name = "^" + name[0]
    return name + ABC_KEY_SUFFIX[mode]


def _dur_token(beats: float) -> str:
    if abs(beats - 1.0) < 1e-6:
        return ""
    if abs(beats - 0.5) < 1e-6:
        return "/2"
    if abs(beats - 2.0) < 1e-6:
        return "2"
    return f"/{int(round(1 / beats))}" if beats < 1 else str(int(round(beats)))


def generate_melody(profile: dict, req: ComposeRequest) -> dict:
    """按舒适区与换声点硬约束生成 ABC 旋律与音符表。"""
    analysis = profile.get("analysis", {})
    if not analysis.get("ok"):
        raise ValueError("声域档案不完整，请先完成采样分析")

    a = analysis["comfortable_midi"] if req.range_mode == "comfort" else analysis["usable_midi"]
    lo, hi = int(math.ceil(a[0])), int(math.floor(a[1]))
    if hi - lo < 5:
        lo, hi = int(math.floor(a[0])), int(math.ceil(a[1]))
    root, mode = choose_key(profile, req)
    scale = MAJOR if mode == "major" else MINOR
    allowed = sorted({root + octv * 12 + deg for octv in range(2, 8) for deg in scale if lo <= root + octv * 12 + deg <= hi})
    if len(allowed) < 4:
        allowed = sorted(set(range(lo, hi + 1)))

    passaggio = analysis.get("passaggio") or {}
    pass_midi = passaggio.get("midi")

    rng = random.Random(req.seed)
    bpm = req.bpm if 50 <= req.bpm <= 220 else (86 if mode == "minor" else 104)
    notes: list[dict] = []
    abc_bars: list[str] = []
    section_map: list[dict] = []
    beat_cursor = 0.0

    for sec_idx, (section, bars, energy) in enumerate(SECTIONS):
        section_map.append({"section": section, "start_beat": beat_cursor, "bars": bars})
        if section == "Intro":
            for _ in range(bars):
                abc_bars.append("z4")
            beat_cursor += bars * 4
            continue

        target_center = lo + (hi - lo) * energy
        cur = min(allowed, key=lambda m: abs(m - target_center))
        for bar in range(bars):
            slots = [1.0, 1.0, 1.0, 1.0] if rng.random() < 0.65 else [0.5, 0.5, 1.0, 1.0, 1.0]
            bar_notes: list[list[float]] = []
            bcur = cur
            for s_i, dur in enumerate(slots):
                # 级进优先，偶尔小跳
                step = rng.choices([-2, -1, 0, 1, 2], weights=[1, 3, 2, 3, 1])[0]
                cand = bcur + step
                if cand not in allowed:
                    cand = min(allowed, key=lambda m: abs(m - bcur))
                # 乐句末落稳定音
                if bar == bars - 1 and s_i == len(slots) - 1:
                    cand = min(allowed, key=lambda m: abs(m - (root + 12 * (bcur // 12))))
                bar_notes.append([cand, dur])
                bcur = cand

            # 换声点保护放在整小节排完之后：若小节内出现换声区附近的长音，
            # 把长音拆成等时值的两个八分音符并限制跳进 <=3；总拍数严格保持 4 拍
            if pass_midi is not None and any(abs(m - pass_midi) <= 1 and d > 0.5 for m, d in bar_notes):
                expanded: list[list[float]] = []
                prev = cur
                for m, d in bar_notes:
                    if abs(m - prev) > 3:
                        safe = [x for x in allowed if abs(x - prev) <= 3]
                        m = min(safe, key=lambda x: abs(x - m)) if safe else prev
                    for _ in range(int(round(d / 0.5))):
                        expanded.append([m, 0.5])
                    prev = m
                bar_notes = expanded

            bar_tokens = []
            for m, dur in bar_notes:
                notes.append({
                    "midi": int(m), "name": note_name(int(m)),
                    "start_beat": round(beat_cursor, 2), "dur": dur, "section": section,
                })
                bar_tokens.append(_abc_pitch(int(m)) + _dur_token(dur))
                beat_cursor += dur
            cur = int(bar_notes[-1][0])
            abc_bars.append(" ".join(bar_tokens))

    header = (
        f"X:1\nT:{req.title}\n"
        f"C:声域工坊 / {req.singer}\n"
        "M:4/4\nL:1/4\n"
        f"Q:1/4={bpm}\n"
        f"K:{_abc_key(root, mode)}\n"
    )
    sections_abc = []
    k = 0
    for section, bars, _ in SECTIONS:
        chunk = abc_bars[k : k + bars]
        k += bars
        sections_abc.append(f"% {section}\n" + "| ".join(chunk) + " |")
    abc = header + "\n".join(sections_abc) + "\n"

    # 约束合规复核（给前端/用户看硬证据）
    out_of_range = [n for n in notes if not (lo <= n["midi"] <= hi)]
    pass_violations = 0
    if pass_midi is not None:
        for i, n in enumerate(notes):
            if abs(n["midi"] - pass_midi) <= 1:
                if n["dur"] > 0.5:
                    pass_violations += 1
                if i > 0 and abs(n["midi"] - notes[i - 1]["midi"]) > 4:
                    pass_violations += 1

    return {
        "title": req.title,
        "singer": req.singer,
        "key": f"{NOTE_NAMES[root]} {'小调' if mode == 'minor' else '大调'}",
        "bpm": bpm,
        "range": [lo, hi],
        "passaggio_midi": pass_midi,
        "notes": notes,
        "section_map": section_map,
        "abc": abc,
        "total_beats": beat_cursor,
        "estimated_sec": round(beat_cursor * 60 / bpm, 1),
        "constraints": {
            "ok": not out_of_range and pass_violations == 0,
            "out_of_range_notes": len(out_of_range),
            "passaggio_violations": pass_violations,
            "rule": "所有旋律音落在舒适区/可用区；换声点附近不留长音、不做大跳",
        },
    }


def _varlen(value: int) -> bytes:
    buf = [value & 0x7F]
    value >>= 7
    while value:
        buf.append((value & 0x7F) | 0x80)
        value >>= 7
    return bytes(reversed(buf))


def export_midi(melody: dict, path: str | Path) -> Path:
    """导出标准 MIDI Type 0（人声旋律轨），不依赖 mido。"""
    bpm = melody["bpm"]
    tpq = 480
    tempo = int(round(60_000_000 / bpm))
    events: list[tuple[int, bytes]] = []
    events.append((0, b"\xff\x51\x03" + tempo.to_bytes(3, "big")))
    events.append((0, b"\xff\x03\x05Vocal"))
    events.append((0, b"\xc0\x00"))  # Acoustic Grand Piano 作为预览音色
    for n in melody["notes"]:
        on = int(round(n["start_beat"] * tpq))
        off = int(round((n["start_beat"] + n["dur"]) * tpq))
        events.append((on, bytes([0x90, n["midi"], 90])))
        events.append((off, bytes([0x80, n["midi"], 0])))
    events.sort(key=lambda e: e[0])

    track = bytearray()
    last = 0
    for tick, data in events:
        track += _varlen(tick - last) + data
        last = tick
    track += b"\x00\xff\x2f\x00"

    header = b"MThd" + struct.pack(">IHHH", 6, 0, 1, tpq)
    chunk = b"MTrk" + struct.pack(">I", len(track)) + bytes(track)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + chunk)
    return path
