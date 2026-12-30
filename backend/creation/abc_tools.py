"""ABC 乐谱解析与原曲旋律参考分析。"""
from __future__ import annotations

import re
from pathlib import Path

from ..analysis.comfort import NOTE_NAMES, midi_to_hz, note_name
from .comfy_bridge import ComfyError, build_sheetsage2_workflow, submit, upload_audio, wait_result

SECTION_ALIASES = {
    "intro": "Intro", "verse": "Verse", "chorus": "Chorus", "bridge": "Bridge", "outro": "Outro",
    "pre-chorus": "Verse", "prechorus": "Verse", "hook": "Chorus", "refrain": "Chorus",
}
NOTE_RE = re.compile(r"([\^_=]*)([A-Ga-g])([,']*)(\d*)((?:/+)(\d*)?)?")
REST_RE = re.compile(r"([zZxX])(\d*)((?:/+)(\d*)?)?")
LETTER_SEMITONE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def _mult(digits: str, slashes: str) -> float:
    m = float(digits) if digits else 1.0
    if slashes:
        count = slashes.count("/")
        m /= 2 ** count
        # 形如 /2 的写法：分母数字作为除数
        tail = re.search(r"/(\d+)$", slashes)
        if tail:
            m /= int(tail.group(1)) / (2 ** (count - 1)) if count > 1 else 1.0
            if count == 1:
                m = 1.0 / int(tail.group(1))
    return m


def _abc_pitch_midi(acc: str, letter: str, octave_marks: str) -> int:
    semitone = LETTER_SEMITONE[letter.upper()]
    if letter.islower():
        base = 72  # c = C5
    else:
        base = 60  # C = C4
    base += 12 * (octave_marks.count("'") - octave_marks.count(","))
    for ch in acc:
        if ch == "^":
            base += 1
        elif ch == "_":
            base -= 1
        elif ch == "=":
            pass
    return base


def _parse_key(k: str) -> str:
    k = k.strip()
    m = re.match(r"([A-G][#b]?)(m|min|minor|maj|major)?", k, re.I)
    if not m:
        return "C 大调"
    name = m.group(1).replace("b", "b")
    minor = (m.group(2) or "").lower().startswith("m") and not (m.group(2) or "").lower().startswith("maj")
    return f"{name} {'小调' if minor else '大调'}"


def parse_abc(abc: str, title: str = "原曲", singer: str = "原曲") -> dict:
    """把 ABC 解析成与 compose 输出兼容的 melody 结构（用于音节预算与导出）。"""
    bpm, num, den, unit = 120.0, 4, 4, 0.5
    key = "C 大调"
    voices: dict[str, list[str]] = {}
    current_voice = "default"
    current_section = "Verse"
    sections: list[tuple[str, float, float]] = []
    notes: list[dict] = []
    beat = 0.0
    section_start = 0.0
    section_last_note = 0.0
    has_vocal_voice = False
    in_voice_section = False

    def flush_section() -> None:
        nonlocal section_start
        if notes and notes[-1]["section"] == current_section and section_last_note >= section_start:
            sections.append((current_section, section_start, section_last_note))
        section_start = beat

    for raw in abc.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("%"):
            if not line.startswith("%%"):
                label = line.lstrip("% ").strip().split()[0].lower() if line.lstrip("% ").strip() else ""
                mapped = SECTION_ALIASES.get(label)
                if mapped:
                    flush_section()
                    current_section = mapped
            continue
        if re.match(r"^[A-Za-z]:", line):
            if line.startswith("Q:"):
                m = re.search(r"=\s*(\d+(?:\.\d+)?)", line)
                if m:
                    bpm = float(m.group(1))
            elif line.startswith("M:"):
                try:
                    num, den = map(int, line[2:].strip().split("/", 1))
                except ValueError:
                    pass
            elif line.startswith("L:"):
                try:
                    a, b = line[2:].strip().split("/", 1)
                    unit = float(a) / float(b) * 4.0  # 转成四分音符拍数
                except Exception:  # noqa: BLE001
                    pass
            elif line.startswith("K:"):
                key = _parse_key(line[2:].strip())
            elif line.startswith("T:"):
                title = line[2:].strip() or title
            elif line.startswith("V:"):
                name = line[2:].strip().split()[0]
                current_voice = name
                voices.setdefault(name, [])
                if any(x in name.lower() for x in ("vocal", "sing", "lead", "voice")):
                    has_vocal_voice = True
            continue

        # 去掉和弦标记与内联字段
        body = re.sub(r'"[^"]*"', " ", line)
        body = re.sub(r"\[[A-Za-z]:[^\]]*\]", " ", body)
        if "vocal" in current_voice.lower() or not has_vocal_voice:
            pass
        elif has_vocal_voice:
            continue
        # 按小节线拆分，逐个 token 推进拍子
        tokens = re.findall(r"\|+|\S+", body)
        for tok in tokens:
            if tok.startswith("|") or tok.startswith(":") or tok in ("[", "]", "{", "}"):
                continue
            pos = 0
            while pos < len(tok):
                ch = tok[pos]
                m = NOTE_RE.match(tok, pos)
                if m:
                    acc, letter, marks, digits = m.group(1), m.group(2), m.group(3), m.group(4)
                    slash_part = m.group(5) or ""
                    dur = unit * _mult(digits, slash_part or "")
                    midi = _abc_pitch_midi(acc, letter, marks)
                    notes.append({
                        "midi": midi, "name": note_name(midi),
                        "start_beat": round(beat, 3), "dur": round(max(0.05, dur), 3),
                        "section": current_section,
                    })
                    beat += dur
                    section_last_note = beat
                    pos = m.end()
                    continue
                m = REST_RE.match(tok, pos)
                if m:
                    digits, slash_part = m.group(2), m.group(3) or ""
                    beat += unit * _mult(digits, slash_part)
                    pos = m.end()
                    continue
                pos += 1
        # 每行结束不额外加拍

    if not notes:
        raise ValueError("ABC 里没有解析到音符，请检查内容是否为有效乐谱")

    flush_section()
    # 合并重复段落为 section_map
    section_map = []
    for name, start, end in sections:
        bars = max(1, int(round((end - start) / 4.0)))
        section_map.append({"section": name, "start_beat": round(start, 2), "bars": bars})
    # 用音符实际所属段落校正 section_map
    if not section_map:
        section_map = [{"section": "Verse", "start_beat": 0, "bars": max(1, int(round(beat / 4.0)))}]

    melody = {
        "title": title, "singer": singer, "key": key, "bpm": int(round(bpm)),
        "range": [min(n["midi"] for n in notes), max(n["midi"] for n in notes)],
        "passaggio_midi": None,
        "notes": notes,
        "section_map": section_map,
        "abc": abc,
        "total_beats": round(beat, 2),
        "estimated_sec": round(beat * 60.0 / bpm, 1),
        "constraints": {"ok": True, "out_of_range_notes": 0, "passaggio_violations": 0, "rule": "原曲旋律（ABC 解析）"},
        "source": "abc",
    }
    return melody


def _extract_abc_from_history(history: dict) -> str:
    """在 ComfyUI history 输出中找 ABC 文本（字段名随节点版本可能变化，递归扫描）。"""
    def walk(obj):
        if isinstance(obj, str):
            if "X:" in obj and ("K:" in obj or "M:" in obj):
                return obj
        elif isinstance(obj, dict):
            for v in obj.values():
                r = walk(v)
                if r:
                    return r
        elif isinstance(obj, (list, tuple)):
            for v in obj:
                r = walk(v)
                if r:
                    return r
        return None
    return walk(history.get("outputs") or {}) or ""


def analyze_reference_audio(audio_path: str | Path, mode: str = "full", timeout: float = 300.0) -> dict:
    """调用本机 ComfyUI SheetSage2，从原曲音频提取 ABC 旋律。"""
    audio_path = Path(audio_path)
    if not audio_path.is_file():
        raise FileNotFoundError(audio_path)
    try:
        name = upload_audio(audio_path)
        wf = build_sheetsage2_workflow(name, mode)
        pid = submit(wf)
        history = wait_result(pid, timeout=timeout)
    except ComfyError as exc:
        raise RuntimeError(f"ComfyUI 不可用或转谱失败：{exc}") from exc
    abc = _extract_abc_from_history(history)
    if not abc.strip():
        raise RuntimeError("SheetSage2 没有返回 ABC 文本（可能音频无人声或节点输出格式变化）")
    melody = parse_abc(abc, title=audio_path.stem, singer="原曲")
    return {"ok": True, "abc": abc, "melody": melody, "source": str(audio_path)}
