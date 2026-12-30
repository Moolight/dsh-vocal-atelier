"""词曲编分部件工作台：作曲 / 作词 / 编曲 / 演唱 各自独立重生成。"""
from __future__ import annotations

import copy
import json
import random
from pathlib import Path

from ..analysis.comfort import note_name
from ..config import SONGS_DIR, ensure_dirs
from ..io.profile_store import safe_name
from .arranger import build_arrangement
from .comfy_bridge import build_yue2_workflow
from .composer import ComposeRequest, generate_melody
from .lyricist import check_lyrics_budget
from .lyrics_gen import generate_lyrics

PARTS = {
    "melody": {"label": "作曲（旋律）", "affects": "调性、速度、音域、音符位；会牵动作词预算与编曲和弦"},
    "lyrics": {"label": "作词", "affects": "歌词内容与音节预算；不改变旋律，但必须对上每段音符位"},
    "arrangement": {"label": "编曲", "affects": "风格、和弦进行、分轨与混音提示；不改变旋律与歌词"},
    "vocals": {"label": "演唱", "affects": "按旋律+歌词+声域约束生成演唱工作流；不改变词曲编本身"},
}


def _state_path(singer: str, title: str) -> Path:
    ensure_dirs()
    return SONGS_DIR / f"{safe_name(singer)}-{safe_name(title)}.workbench.json"


def load_workbench(singer: str, title: str) -> dict | None:
    p = _state_path(singer, title)
    if p.is_file():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return None
    return None


def save_workbench(state: dict) -> None:
    p = _state_path(state.get("singer", "默认歌手"), state.get("title", "未命名作品"))
    p.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _lyrics_budget(lyrics: str, melody: dict | None, lang: str = "zh") -> dict | None:
    if not lyrics or not melody:
        return None
    return check_lyrics_budget(lyrics, melody, lang)


def regenerate_part(profile: dict, state: dict, part: str, options: dict | None = None) -> dict:
    """只重生成指定部件，其余部件保持不变；返回新状态与下游影响提示。"""
    options = options or {}
    state = copy.deepcopy(state or {})
    if not profile or not profile.get("analysis", {}).get("ok"):
        raise ValueError("声域档案不完整，请先完成采样或练声")

    singer = state.get("singer") or profile.get("singer") or "默认歌手"
    title = state.get("title") or "未命名作品"
    mood = options.get("mood") or state.get("mood") or "温柔"
    style = options.get("style") or state.get("style") or "pop"
    lang = options.get("lang") or state.get("lang") or "zh"
    mode = state.get("mode") or "fresh"
    reference = state.get("reference") or {}
    melody = state.get("melody")
    lyrics = state.get("lyrics") or ""
    arrangement = state.get("arrangement")
    seed = int(options.get("seed") or state.get("seed") or 42)

    state.update({"singer": singer, "title": title, "mood": mood, "style": style, "lang": lang, "mode": mode})

    if part == "melody":
        req = ComposeRequest(
            singer=singer, title=title, mood=mood, style=style,
            bpm=int(options.get("bpm") or state.get("bpm") or 0),
            key=options.get("key") or state.get("key") or "",
            range_mode=options.get("range_mode") or state.get("range_mode") or "comfort",
            seed=seed,
        )
        new_melody = generate_melody(profile, req)
        new_arr = build_arrangement(profile, new_melody, style)
        state.update({
            "melody": new_melody, "arrangement": new_arr,
            "key": new_melody["key"], "bpm": new_melody["bpm"], "seed": seed,
        })
        budget = _lyrics_budget(lyrics, new_melody, lang)
        stale = {"lyrics": bool(lyrics and budget and not budget["ok"]), "arrangement": False}
        msg = "旋律已重新生成（调性/速度/音域随之更新）。"
        if stale["lyrics"]:
            msg += " 歌词音符位已变，建议重新作词或点「检查音节预算」。"
        result = {"ok": True, "part": "melody", "melody": new_melody, "arrangement": new_arr,
                  "lyrics_budget": budget, "stale": stale, "message": msg}

    elif part == "lyrics":
        target = reference.get("melody") if (mode != "fresh" and reference.get("melody")) else melody
        if not target:
            raise ValueError("还没有旋律，请先生成或载入旋律")
        res = generate_lyrics(target, mood=mood, lang=lang, seed=seed)
        engine_label = res["engine_label"]
        note = res["note"]
        llm_used = False
        if options.get("use_llm", True):
            try:
                from .. import llm
                if llm.is_ready():
                    lr = llm.generate_lyrics_llm(target, mood=mood, lang=lang, seed=seed)
                    if lr.get("ok"):
                        res["lyrics"] = lr["lyrics"]
                        res["budget"] = lr["budget"]
                        engine_label = "大模型（" + ("本地 Qwen" if llm.load_config().get("mode") == "local" else "网络 API") + "）"
                        note = "歌词由已配置的大模型按音符位生成，并通过本地音节预算校验。"
                        llm_used = True
                    else:
                        note += " 大模型输出未通过音节预算，已回退本地模板。"
            except Exception as exc:  # noqa: BLE001
                note += f" 大模型调用失败（{exc}），已回退本地模板。"
        state["lyrics"] = res["lyrics"]
        state["seed"] = seed
        stale = {"melody": False, "arrangement": False}
        msg = ("歌词已由大模型重新生成，并通过音节预算对账。" if llm_used else "歌词已重新生成，并按当前旋律完成音节预算对账。")
        if mode != "fresh" and reference.get("melody"):
            msg = "歌词已按【原曲旋律】的音符位重新生成并对账（不是按你新写的旋律）。"
        result = {"ok": True, "part": "lyrics", "lyrics": res["lyrics"], "budget": res["budget"],
                  "engine": "llm" if llm_used else res["engine"], "engine_label": engine_label, "note": note,
                  "llm_used": llm_used,
                  "stale": stale, "message": msg}

    elif part == "arrangement":
        if not melody:
            raise ValueError("还没有旋律，请先生成或载入旋律")
        new_arr = build_arrangement(profile, melody, style)
        state.update({"arrangement": new_arr, "style": style})
        result = {"ok": True, "part": "arrangement", "arrangement": new_arr, "style": style,
                  "stale": {}, "message": f"编曲已按「{new_arr.get('style_label', style)}」重新生成，旋律与歌词不变。"}

    elif part == "vocals":
        if not lyrics.strip():
            raise ValueError("还没有歌词，请先生成或填写歌词")
        target_melody = reference.get("melody") if (mode != "fresh" and reference.get("melody")) else melody
        if not target_melody:
            raise ValueError("还没有旋律，请先生成旋律")
        if not arrangement:
            arrangement = build_arrangement(profile, target_melody, style)
        style_prompt = arrangement.get("style_prompt", "")
        warnings = []
        abc = ""
        if mode != "fresh":
            abc = reference.get("abc") or ""
            if not abc:
                raise ValueError("原伴奏模式需要先提取原曲旋律（SheetSage2）或粘贴 ABC")
            style_prompt = style_prompt + ", cover the original melody from the ABC, keep phrasing aligned"
            warnings.append("按原曲旋律重唱时，新词与原旋律音节结构不一致会导致吐字不清；请用原曲音符位写词（作词步骤已按原曲对账）。")
            warnings.append("当前 YuE2 输出的是整曲（含伴奏），不能直接把新人声叠回原伴奏；要保留原伴奏需人声分离/歌唱克隆模型，本版本暂未内置。")
        workflow = build_yue2_workflow(
            style=style_prompt, lyrics=lyrics,
            duration=float(target_melody.get("estimated_sec") or 240),
            seed=seed, title=title, abc=abc,
        )
        state["workflow"] = workflow
        state["seed"] = seed
        result = {"ok": True, "part": "vocals", "workflow": workflow, "warnings": warnings,
                  "stale": {}, "message": "演唱工作流已构造（未提交）。点击「提交本机 ComfyUI 生成」才会真正开始合成。"}

    else:
        raise ValueError(f"未知部件：{part}")

    result["state"] = state
    result["parts"] = PARTS
    save_workbench(state)
    return result
