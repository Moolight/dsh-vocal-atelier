"""离线作词生成：按旋律每小节音符位自动填词并对账。

说明：这是本地模板/韵律词库生成，不依赖大模型；能保证音节预算与结构标准，
但文采有限，可在此结果上手动改词，或用本地 LLM 进一步润色。
"""
from __future__ import annotations

import math

from .lyricist import check_lyrics_budget, count_syllables, parse_lyrics_sections

POOLS_ZH = {
    "温柔": {
        "verse": ["灯落在窗边", "把今天放慢", "风经过长街", "夜色轻轻来", "我坐在这里", "听心跳安静", "月光铺满地", "旧信翻到一半"],
        "chorus": ["我轻轻唱你听", "让风把话带走", "这一刻别太快", "把名字留在心里", "灯光慢慢亮起", "我们都不说话", "就这样到天亮", "把温柔留给今晚"],
    },
    "开心": {
        "verse": ["阳光落肩头", "今天很轻快", "风吹过发梢", "脚步跟着拍", "街角的花开", "笑容藏不住", "好天气正好", "把烦恼丢身后"],
        "chorus": ["把好心情唱出来", "连风都在跟着笑", "今天就要大声唱", "让快乐绕一圈", "阳光洒满整条街", "我们一起向前跑", "这一刻刚刚好", "把好心情留给明天"],
    },
    "难过": {
        "verse": ["雨停在路口", "话没说出口", "灯影拉得很长", "一个人慢慢走", "旧照片泛黄", "心事放轻一点", "风从背后吹来", "眼眶有点发热"],
        "chorus": ["把心事放轻一点", "慢慢走总会天亮", "眼泪不用急着擦", "风会替你回答", "我在原地等你", "等雨停等天亮", "把难过唱成歌", "让夜色慢慢过去"],
    },
    "燃": {
        "verse": ["光从远处亮起", "心跳跟着节拍", "脚步别停下来", "把犹豫都甩开", "风吹乱了头发", "前方路还很长", "握紧手里的光", "这一刻只管向前"],
        "chorus": ["别停下继续往前", "把心跳交给节拍", "这一刻只管向前", "让所有光都亮起", "我们一起冲过去", "没有人能拦住我", "把名字喊向天空", "直到终点才停下"],
    },
    "夜晚": {
        "verse": ["星光浮在海上", "夜把城市抱紧", "闭上眼听潮声", "梦慢慢靠岸", "远处灯火稀疏", "风轻轻吹过来", "月亮挂在窗边", "世界安静下来"],
        "chorus": ["夜把城市抱得很轻", "闭上眼听潮声", "梦慢慢靠岸", "星光落在你肩上", "让夜再长一点", "把心事交给风", "等天亮再说再见", "这一夜慢慢收藏"],
    },
    "安静": {
        "verse": ["夜色慢慢沉下来", "把声音放得很轻", "窗外只剩一点光", "陪着心跳慢慢听", "风停在树梢", "书页翻到一半", "茶凉了也没关系", "时间慢一点也好"],
        "chorus": ["把声音放得很轻", "陪着心跳慢慢听", "窗外只剩一点光", "让夜慢慢沉下来", "什么都不用说", "就这样安静坐着", "把今天轻轻收好", "等明天慢慢来"],
    },
}

POOLS_EN = {
    "default": {
        "verse": ["Light falls on the window", "Slow down today", "Wind across the street", "Night comes softly", "I sit right here", "Listen to my heart", "Moonlight on the floor", "Old letters half read"],
        "chorus": ["I sing it soft for you", "Let the wind carry words", "Don't let this moment pass", "Keep your name in my heart", "Lights come slowly up", "We don't say a word", "Stay until the morning", "Leave the gentle night"],
    }
}


def _fit_line(candidates: list[str], slots: int, lang: str, offset: int) -> str:
    """从候选里挑音节数 <= slots 且尽量接近 0.9*slots 的一行。"""
    target = max(1, slots * 0.9)
    ordered = candidates[offset % len(candidates):] + candidates[:offset % len(candidates)]
    fits = [c for c in ordered if count_syllables(c, lang) <= slots]
    if not fits:
        base = ordered[0]
        if lang == "zh":
            return base[:max(1, slots)]
        words = base.split()
        out = []
        for w in words:
            if count_syllables(" ".join(out + [w]), lang) <= slots:
                out.append(w)
        return " ".join(out) or base
    return min(fits, key=lambda c: abs(count_syllables(c, lang) - target))


def _adjust_section(lines: list[str], slots: int, lang: str) -> list[str]:
    """把整段音节总数压进 78%–103% 的音符位区间。"""
    if not lines or slots <= 0:
        return lines
    lo = math.ceil(slots * 0.78)
    hi = math.floor(slots * 1.03)
    lines = [l for l in lines if l.strip()]

    def total() -> int:
        return sum(count_syllables(l, lang) for l in lines)

    guard = 0
    while total() > hi and guard < 200:
        guard += 1
        # 从最长的一行末尾删一个音节（中文删字，英文删最后一个词）
        idx = max(range(len(lines)), key=lambda i: count_syllables(lines[i], lang))
        if lang == "zh":
            if len(lines[idx]) > 2:
                lines[idx] = lines[idx][:-1]
            elif len(lines) > 1:
                lines.pop(idx)
            else:
                break
        else:
            ws = lines[idx].split()
            if len(ws) > 1:
                lines[idx] = " ".join(ws[:-1])
            elif len(lines) > 1:
                lines.pop(idx)
            else:
                break
    guard = 0
    while total() < lo and guard < 200:
        guard += 1
        pad = "啊" if lang == "zh" else " oh"
        lines[-1] = lines[-1] + pad
    return lines


def generate_lyrics(melody: dict, mood: str = "温柔", lang: str = "zh", seed: int = 0) -> dict:
    """按旋律段落与每小节音符位生成完整歌词，并返回预算对账。"""
    if lang == "en":
        pool = POOLS_EN["default"]
    else:
        pool = POOLS_ZH.get(mood) or POOLS_ZH["温柔"]
    notes = melody.get("notes") or []
    blocks = []
    for sec in melody.get("section_map") or []:
        tag = sec["section"]
        if tag == "Intro":
            continue
        start, end = sec["start_beat"], sec["start_beat"] + sec["bars"] * 4
        sec_notes = [n for n in notes if start <= n["start_beat"] < end]
        if not sec_notes:
            continue
        src = pool["chorus"] if tag == "Chorus" else pool["verse"]
        lines = []
        for bar_i, bar_start in enumerate(range(int(start), int(end), 4)):
            slots = sum(1 for n in sec_notes if bar_start <= n["start_beat"] < bar_start + 4)
            if slots <= 0:
                continue
            lines.append(_fit_line(src, slots, lang, seed + bar_i * 3 + len(lines)))
        lines = _adjust_section(lines, len(sec_notes), lang)
        blocks.append((tag, lines))

    text_lines = []
    for tag, lines in blocks:
        text_lines.append(f"[{tag}]")
        text_lines.extend(lines)
        text_lines.append("")
    lyrics = "\n".join(text_lines).strip() + "\n"
    budget = check_lyrics_budget(lyrics, melody, lang)
    return {
        "lyrics": lyrics,
        "budget": budget,
        "engine": "local_template",
        "engine_label": "本地词库模板（离线）",
        "note": "这是按旋律音符位自动填的离线歌词；想要更有文采，可在文本框里手动改写，改完点「检查音节预算」。",
    }
