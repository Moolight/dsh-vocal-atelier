"""作词骨架与音节预算对账（来自本机 YuE2 实测经验）。"""
from __future__ import annotations

import re

STANDARD_TAGS = {"Intro", "Verse", "Chorus", "Bridge", "Outro"}
DEPRECATED_TAGS = {"Pre-Chorus", "Final Chorus", "Hook", "Refrain"}
TAG_RE = re.compile(r"^\s*\[([^\]]+)\]\s*$")
CN_RE = re.compile(r"[\u4e00-\u9fff]")
VOWEL_GROUP_RE = re.compile(r"[aeiouy]+", re.IGNORECASE)


def count_syllables(line: str, lang: str = "zh") -> int:
    text = line.strip()
    if not text:
        return 0
    if lang == "zh" or CN_RE.search(text):
        return len(CN_RE.findall(text))
    words = re.findall(r"[A-Za-z']+", text)
    total = 0
    for w in words:
        n = len(VOWEL_GROUP_RE.findall(w))
        if w.lower().endswith("e") and n > 1:
            n -= 1
        total += max(1, n)
    return total


def melody_note_budget(melody: dict, section: str | None = None) -> int:
    notes = melody["notes"]
    if section:
        notes = [n for n in notes if n["section"].lower() == section.lower()]
    return len(notes)


def parse_lyrics_sections(lyrics: str) -> list[dict]:
    sections: list[dict] = []
    cur: dict | None = None
    for raw in lyrics.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = TAG_RE.match(line)
        if m:
            cur = {"tag": m.group(1), "lines": []}
            sections.append(cur)
        elif cur is not None:
            cur["lines"].append(line)
        else:
            sections.append({"tag": "(无标签)", "lines": [line]})
            cur = sections[-1]
    return sections


def check_lyrics_budget(lyrics: str, melody: dict, lang: str = "zh") -> dict:
    """逐段对账：音节数 vs 旋律音符位，并检查段落标签是否标准。"""
    # 同名段落可能多次出现（Verse/Chorus/Verse/Chorus），按出现次序逐块分配音符位
    blocks: dict[str, list[list[dict]]] = {}
    current_tag = None
    for n in melody["notes"]:
        tag = n["section"]
        if tag != current_tag:
            blocks.setdefault(tag, []).append([])
            current_tag = tag
        blocks[tag][-1].append(n)
    seen: dict[str, int] = {}

    sections = parse_lyrics_sections(lyrics)
    rows = []
    issues = []
    for sec in sections:
        tag = sec["tag"]
        k = seen.get(tag, 0)
        seen[tag] = k + 1
        tag_notes = blocks.get(tag) or []
        chosen = tag_notes[k] if k < len(tag_notes) else (tag_notes[-1] if tag_notes else [])
        budget = len(chosen)
        syllables = sum(count_syllables(l, lang) for l in sec["lines"])
        ratio = syllables / budget if budget else (0.0 if syllables == 0 else 99.0)
        status = "ok" if (budget and 0.75 <= ratio <= 1.05) else ("light" if ratio < 0.75 else "over")
        rows.append({
            "tag": tag,
            "lines": len(sec["lines"]),
            "syllables": syllables,
            "note_slots": budget,
            "ratio": round(ratio, 2),
            "status": status,
        })
        if tag in DEPRECATED_TAGS:
            issues.append(f"标签 [{tag}] 不是生成模型认的标准标签，请改用 [Verse] 或 [Chorus]")
        elif tag not in STANDARD_TAGS and tag != "(无标签)":
            issues.append(f"未知标签 [{tag}]")
        if status == "over":
            issues.append(f"[{tag}] 音节 {syllables} 超出旋律 {budget} 个音符位（超载 {ratio:.2f}×），唱会糊")
        elif status == "light":
            issues.append(f"[{tag}] 音节 {syllables} 少于旋律 {budget} 个音符位，会拖长音或即兴加词")

    return {
        "ok": len(issues) == 0 and len(rows) > 0,
        "rows": rows,
        "issues": issues,
        "hint": "经验值：每段音节数落在音符位的 75%–105%，吐字最清楚。",
    }


def build_lyric_skeleton(melody: dict, theme: str, lang: str = "zh") -> dict:
    """按旋律段落与每行音符位生成可填词骨架；可接外部模型回调填词。"""
    section_map = melody["section_map"]
    notes = melody["notes"]
    outlines = []
    for sec in section_map:
        name = sec["section"]
        if name == "Intro":
            continue
        start, end = sec["start_beat"], sec["start_beat"] + sec["bars"] * 4
        sec_notes = [n for n in notes if start <= n["start_beat"] < end]
        # 按每 4 拍一行切分
        line_budgets = []
        for bar_start in range(int(start), int(end), 4):
            cnt = sum(1 for n in sec_notes if bar_start <= n["start_beat"] < bar_start + 4)
            if cnt:
                line_budgets.append(cnt)
        outlines.append({
            "tag": name,
            "line_budgets": line_budgets,
            "placeholder": "\n".join(
                f"  （第{i+1}行：约 {b} 个音节，押同一韵）" for i, b in enumerate(line_budgets)
            ),
        })

    header = f"# 《{melody['title']}》填词骨架\n# 主题：{theme}｜调性：{melody['key']}｜速度：{melody['bpm']} BPM\n\n"
    body = "\n\n".join(f"[{o['tag']}]\n{o['placeholder']}" for o in outlines)
    return {
        "theme": theme,
        "lang": lang,
        "outlines": outlines,
        "text": header + body + "\n",
        "note": "这是按旋律音节预算生成的填词骨架；把每行的占位句替换成真实歌词后，调用 check_lyrics_budget 对账。",
    }
