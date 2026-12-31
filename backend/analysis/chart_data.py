"""图表分层数据：概览降采样 + 时间窗细化，避免一次性加载/重绘全量轨迹。"""
from __future__ import annotations

import math
from pathlib import Path

from .comfort import note_name
from ..io.profile_store import load_profile, safe_name

OVERVIEW_BUCKET = 1.0   # 概览：每 1 秒一个聚合点（297s 曲 → ~297 点）
WINDOW_BUCKET = 0.12    # 窗口细化：每 120ms 一个聚合点
MAX_OVERVIEW = 600


def _aggregate(points: list[dict], start: float, end: float, bucket: float) -> list[dict]:
    """把原始音高点按时间桶聚合，输出 min/max/median/conf 包络，控制点数。"""
    if end <= start:
        return []
    nb = int(math.ceil((end - start) / bucket))
    if nb <= 0:
        return []
    buckets: dict[int, list[dict]] = {}
    for p in points:
        t = float(p.get("t") or 0)
        if t < start or t >= end:
            continue
        k = min(nb - 1, int((t - start) / bucket))
        buckets.setdefault(k, []).append(p)
    out = []
    for k in range(nb):
        arr = buckets.get(k)
        if not arr:
            continue
        ms = sorted(float(x["midi"]) for x in arr if float(x.get("conf") or 0) >= 0.35)
        if not ms:
            continue
        mid = len(ms) // 2
        out.append({
            "t": round(start + (k + 0.5) * bucket, 3),
            "midi": round(ms[mid], 2),
            "lo": round(ms[0], 2),
            "hi": round(ms[-1], 2),
            "conf": round(sum(float(x.get("conf") or 0) for x in arr) / len(arr), 2),
        })
    return out


def get_chart_data(singer: str, start: float = 0.0, span: float = 30.0,
                   max_points: int = 400, profile: dict | None = None) -> dict:
    """返回 Layering：overview（整首低密）+ window（当前窗高密）+ 时间轴元数据。"""
    profile = profile or load_profile(singer)
    if not profile:
        raise FileNotFoundError(f"找不到声域档案：{safe_name(singer)}")
    a = profile["analysis"]
    curve = ((a.get("timbre") or {}).get("pitch_curve")) or []
    duration = max(1.0, float(a.get("duration_sec") or (curve[-1]["t"] if curve else 1.0)))
    lo_q, hi_q = (a.get("comfortable_midi") or [48, 72])
    y_lo, y_hi = lo_q - 8, hi_q + 8

    # 概览自适应 bucket，保证点数不超过 max_overview
    ob = max(OVERVIEW_BUCKET, duration / MAX_OVERVIEW)
    overview = _aggregate(curve, 0.0, duration, ob)

    # 窗口钳制
    span = min(max(4.0, float(span)), duration)
    start = min(max(0.0, float(start)), max(0.0, duration - span))
    end = min(duration, start + span)
    wb = max(WINDOW_BUCKET, span / max_points)
    window = _aggregate(curve, start, end, wb)

    # 当前窗口的局部诊断（只基于可见数据，用于实时感）
    if window:
        ms = [p["midi"] for p in window]
        med = sorted(ms)[len(ms) // 2]
        spread = (max(p["hi"] for p in window) - min(p["lo"] for p in window))
        in_zone = sum(1 for m in ms if lo_q <= m <= hi_q) / len(ms)
        cur_stat = {
            "median_note": note_name(med), "median_midi": round(med, 1),
            "spread_semitones": round(spread, 1),
            "in_comfort_ratio": round(in_zone, 3),
            "points": len(window),
        }
    else:
        cur_stat = None

    return {
        "ok": True,
        "singer": profile.get("singer") or singer,
        "duration": round(duration, 2),
        "window": [round(start, 2), round(end, 2)],
        "span": round(span, 2),
        "range": [round(y_lo, 1), round(y_hi, 1)],
        "comfortable_midi": [lo_q, hi_q],
        "passaggio": (a.get("passaggio") or {}).get("midi"),
        "overview_bucket": round(ob, 3),
        "window_bucket": round(wb, 3),
        "overview": overview,
        "points": window,
        "window_stats": cur_stat,
        "total_raw_points": len(curve),
    }
