"""双方案生成：偏真实（as_is）vs 按建议优化后（optimized），并给可核对的对照指标。"""
from __future__ import annotations

import copy

from ..analysis.comfort import note_name
from ..config import SONGS_DIR, ensure_dirs
from ..io.profile_store import safe_name
from .arranger import build_arrangement
from .composer import ComposeRequest, generate_melody
from .coaching import build_coaching_plan


def _risk_stats(melody: dict, profile: dict) -> dict:
    a = profile["analysis"]
    lo, hi = a["comfortable_midi"]
    notes = melody["notes"]
    pm = (a.get("passaggio") or {}).get("midi")
    outside = sum(1 for n in notes if not (lo <= n["midi"] <= hi))
    pass_touch = sum(1 for n in notes if pm is not None and abs(n["midi"] - pm) <= 1)
    pass_long = sum(1 for n in notes if pm is not None and abs(n["midi"] - pm) <= 1 and n["dur"] > 0.5)
    used = [n["midi"] for n in notes]
    return {
        "span_semitones": (max(used) - min(used)) if used else 0,
        "range_used": f"{note_name(min(used))} – {note_name(max(used))}" if used else "-",
        "note_count": len(notes),
        "outside_comfort": outside,
        "outside_ratio": round(outside / max(1, len(notes)), 3),
        "passaggio_touch": pass_touch,
        "passaggio_long_risk": pass_long,
        "constraints_ok": melody["constraints"]["ok"],
    }


def build_variants(profile: dict, req: ComposeRequest, save: bool = True) -> dict:
    """同一主题/种子下生成两版，差异只来自「是否应用舒适区优化」。"""
    a = profile["analysis"]
    plan = build_coaching_plan(profile, save=False)
    endurance = (a.get("timbre") or {}).get("longest_stable_phrase_sec") or 0.0

    # A：偏真实——保留现有音域与换声痕迹，不避让、不收窄
    raw_profile = copy.deepcopy(profile)
    raw_profile["analysis"]["passaggio"] = None
    req_as_is = copy.copy(req)
    req_as_is.range_mode = "usable"
    req_as_is.bpm = req.bpm
    as_is_melody = generate_melody(raw_profile, req_as_is)
    as_is_arr = build_arrangement(profile, as_is_melody, req.style)
    as_is_arr["style_prompt"] = (
        f"{as_is_arr['style_tags'] if 'style_tags' in as_is_arr else as_is_arr['style_prompt'].split(',')[0]}, "
        f"natural unforced delivery, authentic current tessitura {a['comfortable_range']}, "
        f"preserve natural register transition around {(a.get('passaggio') or {}).get('name', 'middle')}, "
        f"{req.bpm or as_is_melody['bpm']} BPM, {as_is_melody['key']}"
    )

    # B：优化后——锁定舒适区、避让换声点、耐力不匹配时略放慢速度
    req_opt = copy.copy(req)
    req_opt.range_mode = "comfort"
    if not req.bpm and endurance and endurance < 3.0:
        req_opt.bpm = max(60, as_is_melody["bpm"] - 6)
    opt_melody = generate_melody(profile, req_opt)
    opt_arr = build_arrangement(profile, opt_melody, req.style)
    pass_name = (a.get("passaggio") or {}).get("name", "无")
    opt_arr["style_prompt"] = (
        f"{opt_arr['style_prompt']}, optimized tessitura within {a['comfortable_range']}, "
        f"avoid sustained notes at {pass_name}, stable breath support, "
        f"recommended key {opt_melody['key']}"
    )

    result = {
        "singer": profile.get("singer", "歌手"),
        "title": req.title,
        "theme": req.mood,
        "style": req.style,
        "as_is": {
            "label": "偏真实 · 原样还原",
            "description": "保留当前音区习惯与换声痕迹，如实呈现现阶段声音，不做避让优化。",
            "melody": as_is_melody,
            "arrangement": as_is_arr,
            "stats": _risk_stats(as_is_melody, profile),
        },
        "optimized": {
            "label": "按建议优化后",
            "description": "锁定舒适区核心、避让换声点长音、按气息耐力调整乐句与速度。",
            "melody": opt_melody,
            "arrangement": opt_arr,
            "stats": _risk_stats(opt_melody, profile),
            "applied_advice": [x["title"] for x in plan["actions"][:4]],
        },
        "comparison": {
            "comfort_zone": a["comfortable_range"],
            "passaggio": pass_name,
            "coaching_highlights": [x["title"] for x in plan["actions"] if x["priority"] == "high"],
            "delta_outside_comfort": _risk_stats(opt_melody, profile)["outside_comfort"]
                                     - _risk_stats(as_is_melody, profile)["outside_comfort"],
            "delta_passaggio_long": _risk_stats(opt_melody, profile)["passaggio_long_risk"]
                                    - _risk_stats(as_is_melody, profile)["passaggio_long_risk"],
            "verdict": "优化版把更多音符收进舒适区并减少换声点长音风险；偏真实版更适合做现阶段对照与声音诊断。",
        },
    }

    if save:
        ensure_dirs()
        base = f"{safe_name(profile.get('singer', '歌手'))}-{safe_name(req.title)}"
        for kind in ("as_is", "optimized"):
            m = result[kind]["melody"]
            (SONGS_DIR / f"{base}.{kind}.abc").write_text(m["abc"], encoding="utf-8")
        import json
        (SONGS_DIR / f"{base}.variants.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return result
