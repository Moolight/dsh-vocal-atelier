"""懒人模式：零配置今日推荐 + 一句话一键出歌。"""
from __future__ import annotations

import random
from pathlib import Path

from .analysis.comfort import note_name
from .creation.arranger import build_arrangement
from .creation.comfy_bridge import build_yue2_workflow
from .creation.composer import ComposeRequest, generate_melody
from .creation.lyricist import check_lyrics_budget, count_syllables
from .io.exporters import export_bundle
from .io.profile_store import load_profile, safe_name
from .training.coach import training_status

MOOD_STYLE = {
    "温柔": "ballad", "安静": "ballad", "抒情": "ballad", "慢": "ballad",
    "开心": "pop", "轻快": "pop", "明亮": "pop",
    "难过": "folk", "悲伤": "folk", "一个人": "folk", "想念": "folk",
    "燃": "anime", "激动": "anime", "热血": "anime",
    "夜晚": "ambient", "梦幻": "ambient", "放松": "ambient",
    "爵士": "jazz", "慵懒": "jazz",
}

MOOD_LINES = {
    "温柔": ["灯轻轻落在窗边", "把今天慢慢放下来", "风经过安静的街", "我在这里等你回来"],
    "安静": ["夜色慢慢沉下来", "把声音放得很轻", "窗外只剩一点光", "陪着心跳慢慢听"],
    "开心": ["阳光落在肩膀上", "今天走得轻快些", "把好心情唱出来", "连风都在跟着笑"],
    "难过": ["雨停在旧的路口", "有些话没有说出口", "把心事放轻一点", "慢慢走总会天亮"],
    "燃": ["光从远处亮起来", "别停下继续往前", "把心跳交给节拍", "这一刻只管向前"],
    "夜晚": ["星光浮在海上", "夜把城市抱得很轻", "闭上眼听潮声", "梦慢慢靠岸"],
}

CHEERS = [
    "不用懂乐理，跟着做就行，今天也是从零开始的好日子。",
    "唱得不好听太正常了，嗓子也是肌肉，练几次就会稳。",
    "只要出声就算赢，别跟别人比，只跟昨天的自己比。",
    "破音不是失败，是身体在告诉你这里该放轻一点。",
]


def today_plan() -> dict:
    st = training_status()
    lid = st["recommended_lesson"]
    lesson = next((x for x in st["lessons"] if x["id"] == lid), st["lessons"][0])
    done = st["completed_count"]
    return {
        "lesson_id": lesson["id"],
        "title": lesson["title"],
        "level": lesson["level"],
        "duration_min": lesson["duration_min"],
        "why_short": lesson["why"].split("。")[0] + "。",
        "steps_short": lesson["steps"][:2],
        "target_note": lesson.get("target_note"),
        "target_hz": lesson.get("target_hz"),
        "cheer": CHEERS[done % len(CHEERS)],
        "completed": done,
        "total": st["total_count"],
        "suggest_sampling": done >= 3,
        "latest_best": st["best"].get(lesson["id"]),
    }


def _profile_from_training(singer: str) -> dict | None:
    """没做过采样时，用最近一次训练评估推断一个新手临时舒适区。"""
    from .config import DATA

    attempts = sorted((DATA / "training" / "attempts").glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not attempts:
        return None
    import json
    last = json.loads(attempts[0].read_text(encoding="utf-8"))
    m = last.get("metrics") or {}
    if m.get("detected_hz"):
        from .analysis.comfort import hz_to_midi
        center = hz_to_midi(m["detected_hz"])
    else:
        center = 60.0  # C4
    lo, hi = round(center - 4), round(center + 4)
    return {
        "singer": singer, "mode": "lazy_bootstrap",
        "analysis": {
            "ok": True,
            "comfortable_range": f"{note_name(lo)} – {note_name(hi)}",
            "usable_range": f"{note_name(lo - 2)} – {note_name(hi + 2)}",
            "comfortable_midi": [lo, hi],
            "usable_midi": [lo - 2, hi + 2],
            "recommended_keys": [{"key": f"{note_name(lo % 12)} 大调", "score": 0.8}],
            "passaggio": None,
            "per_note": {},
        },
    }


def _auto_lyrics(melody: dict, mood: str) -> str:
    """按每段每行的音符位，从 mood 词库里挑长度合适的短句，确保预算对账通过。"""
    pool = MOOD_LINES.get(mood) or MOOD_LINES["温柔"]
    notes = melody["notes"]
    lines_out = []
    for sec in melody["section_map"]:
        tag = sec["section"]
        if tag == "Intro":
            continue
        start, end = sec["start_beat"], sec["start_beat"] + sec["bars"] * 4
        lines_out.append(f"[{tag}]")
        for bar_start in range(int(start), int(end), 4):
            slots = sum(1 for n in notes if bar_start <= n["start_beat"] < bar_start + 4)
            if not slots:
                continue
            target = max(2, int(round(slots * 0.88)))
            fits = [s for s in pool if count_syllables(s, "zh") <= slots]
            cand = min(fits or pool, key=lambda s: abs(count_syllables(s, "zh") - target))
            if count_syllables(cand, "zh") > slots:
                cand = cand[:slots]
            lines_out.append(cand)
        lines_out.append("")
    return "\n".join(lines_out).strip() + "\n"


def one_click_compose(singer: str = "懒人歌手", mood: str = "温柔", title: str | None = None) -> dict:
    """一句话出歌：自动挑风格、调性、舒适区、歌词与编曲，并直接打包。"""
    profile = load_profile(singer) or _profile_from_training(singer)
    if not profile:
        raise ValueError("先跟着练一课，或直接做一次 20 秒快速采样，系统才知道你的嗓子在哪儿。")
    style = MOOD_STYLE.get(mood, "ballad")
    title = title or f"{mood}的一首歌"
    req = ComposeRequest(singer=singer, title=title, mood=mood, style=style, range_mode="comfort", seed=random.randint(1, 99999))
    melody = generate_melody(profile, req)
    arrangement = build_arrangement(profile, melody, style)
    lyrics = _auto_lyrics(melody, mood)
    budget = check_lyrics_budget(lyrics, melody, "zh")
    bundle = export_bundle(singer, title, melody, arrangement, lyrics=lyrics, profile=profile, audio_formats=[])
    import urllib.parse
    zip_path = Path(bundle["zip"])
    root = Path(__file__).resolve().parent.parent
    return {
        "ok": True,
        "title": title, "mood": mood, "style": arrangement["style_label"],
        "key": melody["key"], "bpm": melody["bpm"],
        "range": profile["analysis"]["comfortable_range"],
        "profile_source": "声域档案" if load_profile(singer) else "根据最近一次练习推断（建议补一次简单采样更准）",
        "lyrics": lyrics, "budget_ok": budget["ok"], "budget_issues": budget["issues"],
        "abc": melody["abc"], "style_prompt": arrangement["style_prompt"],
        "workflow": build_yue2_workflow(
            style=arrangement["style_prompt"], lyrics=lyrics, duration=melody["estimated_sec"],
            seed=req.seed, title=title,
        ),
        "bundle_zip": bundle["zip"],
        "download_url": "/download/" + urllib.parse.quote(str(zip_path.relative_to(root)).replace("\\", "/")),
        "files": bundle["files"],
    }
