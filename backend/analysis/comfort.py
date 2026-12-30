"""把逐帧基频翻译成人能看懂的舒适区、换声点与调性建议。"""
from __future__ import annotations

import math
from collections import Counter

import numpy as np

from ..config import MIDI_MAX, MIDI_MIN, NOTE_NAMES


def hz_to_midi(freq: float) -> float:
    return 69.0 + 12.0 * math.log2(max(freq, 1e-6) / 440.0)


def midi_to_hz(midi: float) -> float:
    return 440.0 * 2.0 ** ((midi - 69.0) / 12.0)


def note_name(midi: float) -> str:
    m = int(round(midi))
    return f"{NOTE_NAMES[m % 12]}{m // 12 - 1}"


def _weighted_quantile(values: np.ndarray, q: float) -> float:
    if len(values) == 0:
        return 0.0
    return float(np.quantile(values, q))


def _longest_stable_run(times: np.ndarray, voiced: np.ndarray, gap: float = 0.25) -> float:
    if not np.any(voiced):
        return 0.0
    idx = np.flatnonzero(voiced)
    longest = 0.0
    start = idx[0]
    prev = idx[0]
    for i in idx[1:]:
        if times[i] - times[prev] > gap:
            longest = max(longest, times[prev] - times[start])
            start = i
        prev = i
    return max(longest, times[prev] - times[start])


def analyze_pitch(
    times: np.ndarray,
    freqs: np.ndarray,
    confs: np.ndarray,
    sample_rate: int = 22050,
    min_conf: float = 0.6,
    level: str = "simple",
    low_quantile: float = 0.08,
    high_quantile: float = 0.88,
    usable_low_quantile: float = 0.02,
    usable_high_quantile: float = 0.96,
    passaggio_search: int = 5,
    passaggio_sensitivity: float = 1.0,
    extract_timbre: bool = True,
) -> dict:
    """核心统计。level: simple | deep。"""
    voiced = (freqs > 0) & (confs >= min_conf)
    if np.sum(voiced) < 20:
        return {
            "ok": False,
            "error": "没检测到足够清晰的人声基频。请靠近麦克风、减少伴奏和底噪，或换一段更干净的录音。",
            "voiced_frames": int(np.sum(voiced)),
        }

    t = times[voiced]
    f = freqs[voiced]
    c = confs[voiced]
    midi_float = np.array([hz_to_midi(v) for v in f])
    midi_int = np.rint(midi_float).astype(int)
    cents = (midi_float - midi_int) * 100.0
    within = (midi_int >= MIDI_MIN) & (midi_int <= MIDI_MAX)
    t, f, c, midi_float, midi_int, cents = (
        t[within], f[within], c[within], midi_float[within], midi_int[within], cents[within]
    )
    if len(midi_int) < 20:
        return {"ok": False, "error": "音高超出常见人声范围，请检查音频是否为人声或采样率是否正确。"}

    n = len(midi_int)
    counts = Counter(midi_int.tolist())
    low_q = _weighted_quantile(midi_float, low_quantile)
    high_q = _weighted_quantile(midi_float, high_quantile)
    usable_low = _weighted_quantile(midi_float, usable_low_quantile)
    usable_high = _weighted_quantile(midi_float, usable_high_quantile)
    median_midi = float(np.median(midi_float))

    # 每个半音的稳定度：音准偏差小 + 置信度高 + 连续帧占比高
    per_note: dict[str, dict] = {}
    for m in sorted(counts):
        sel = midi_int == m
        idx = np.flatnonzero(sel)
        pitch_std = float(np.std(cents[sel]))
        conf_mean = float(np.mean(c[sel]))
        # 相邻帧是否仍在同一半音（衡量能否稳住）
        keep = 0
        for j in idx:
            if j > 0 and j < n - 1 and midi_int[j - 1] == m and midi_int[j + 1] == m:
                keep += 1
        sustain_ratio = keep / len(idx)
        stability = float(np.clip(
            0.45 * conf_mean
            + 0.35 * max(0.0, 1.0 - pitch_std / 60.0)
            + 0.20 * sustain_ratio,
            0.0, 1.0,
        ))
        share = len(idx) / n
        center_dist = abs(m - median_midi) / 12.0
        strain = float(np.clip(0.6 * center_dist + 0.4 * (1.0 - stability), 0.0, 1.0))
        comfort_score = float(np.clip(0.55 * stability + 0.45 * min(1.0, share / 0.08) - 0.35 * strain, 0, 1))
        label = "舒适" if comfort_score >= 0.62 else ("可用" if comfort_score >= 0.42 else "吃力")
        if m < low_q - 1 or m > high_q + 1:
            label = "吃力" if label != "舒适" else "可用"
        if m < usable_low or m > usable_high:
            label = "危险"
        per_note[note_name(m)] = {
            "midi": m,
            "name": note_name(m),
            "hz": round(midi_to_hz(m), 1),
            "frames": len(idx),
            "share": round(share, 4),
            "cents_std": round(pitch_std, 1),
            "confidence": round(conf_mean, 3),
            "stability": round(stability, 3),
            "comfort": round(comfort_score, 3),
            "label": label,
        }

    # 换声点：舒适区上缘附近的音高抖动峰值
    search_lo = max(MIDI_MIN, int(round(high_q)) - passaggio_search)
    search_hi = min(MIDI_MAX, int(round(high_q)) + max(2, passaggio_search - 1))
    passaggio = None
    best_instability = -1.0
    for m in range(search_lo, search_hi + 1):
        sel = midi_int == m
        if np.sum(sel) < max(8, n * 0.004):
            continue
        idx = np.flatnonzero(sel)
        transitions = float(np.mean((midi_int[np.clip(idx - 1, 0, n - 1)] != m)
                                    | (midi_int[np.clip(idx + 1, 0, n - 1)] != m)))
        jitter = float(np.std(cents[sel])) / 60.0
        instability = (0.6 * transitions + 0.4 * jitter) * passaggio_sensitivity
        if instability > best_instability:
            best_instability = instability
            passaggio = {
                "midi": m,
                "name": note_name(m),
                "hz": round(midi_to_hz(m), 1),
                "instability": round(instability, 3),
                "hint": "这个音附近真声往假声过渡最容易发虚，写旋律时尽量缩短停留、避免大跳落点。",
            }

    # 调性推荐：常用音级 + 音域中心
    pc = np.bincount(np.array([m % 12 for m in midi_int]), minlength=12) / n
    major_tpl = np.array([1.0, 0.25, 0.75, 0.35, 0.95, 0.95, 0.35, 0.9, 0.55, 0.4, 0.75, 0.45])
    minor_tpl = np.array([1.0, 0.3, 0.75, 0.95, 0.35, 0.85, 0.35, 0.9, 0.95, 0.4, 0.7, 0.4])
    keys = []
    for root in range(12):
        for mode, tpl in (("大调", major_tpl), ("小调", minor_tpl)):
            w = np.roll(tpl, root)
            score = float(np.dot(pc, w))
            keys.append({"key": f"{NOTE_NAMES[root]} {mode}", "root": root, "mode": mode, "score": round(score, 4)})
    keys.sort(key=lambda x: -x["score"])
    top_keys = keys[:5]

    overall_conf = float(np.mean(c))
    cents_abs = float(np.mean(np.abs(cents)))
    estimated_range = f"{note_name(low_q)} – {note_name(high_q)}"
    usable_range = f"{note_name(usable_low)} – {note_name(usable_high)}"
    shift_hint = _transpose_hint(median_midi, top_keys[0]["root"])

    # 音色粗特征（深度采样才计算）
    timbre = None
    if level == "deep" and extract_timbre:
        timbre = {
            "median_pitch": note_name(median_midi),
            "mean_confidence": round(overall_conf, 3),
            "mean_pitch_error_cents": round(cents_abs, 1),
            "longest_stable_phrase_sec": round(_longest_stable_run(times, voiced), 2),
            "voiced_ratio": round(float(np.sum(voiced)) / max(1, len(times)), 3),
            "pitch_curve": [
                {"t": round(float(tt), 3), "midi": round(float(mm), 2), "conf": round(float(cc), 2)}
                for tt, mm, cc in list(zip(t[::4], midi_float[::4], c[::4]))[:2000]
            ],
        }

    return {
        "ok": True,
        "level": level,
        "voiced_frames": n,
        "duration_sec": round(float(t[-1] - t[0]), 2) if len(t) > 1 else 0.0,
        "comfortable_range": estimated_range,
        "comfortable_midi": [round(float(low_q), 1), round(float(high_q), 1)],
        "usable_range": usable_range,
        "usable_midi": [round(float(usable_low), 1), round(float(usable_high), 1)],
        "lowest_detected": note_name(min(midi_int)),
        "highest_detected": note_name(max(midi_int)),
        "median_note": note_name(median_midi),
        "passaggio": passaggio,
        "recommended_keys": top_keys,
        "transpose_hint": shift_hint,
        "per_note": per_note,
        "timbre": timbre,
        "summary": (
            f"舒适区约 {estimated_range}，可用区 {usable_range}，换声点附近在 "
            f"{passaggio['name'] if passaggio else '未明显检出'}；"
            f"优先选 {top_keys[0]['key']} 或 {top_keys[1]['key']} 起稿。"
        ),
    }


def _transpose_hint(median_midi: float, key_root: int) -> str:
    # 以舒适区中心音为目标主音/三级音，给一个直观移调方向
    center_pc = int(round(median_midi)) % 12
    diff = (key_root - center_pc + 6) % 12 - 6
    if diff == 0:
        return "当前调性与你的常用音区贴合，无需移调。"
    direction = "升" if diff > 0 else "降"
    return f"若照原调唱着吃力，可尝试整体{direction} {abs(diff)} 个半音，让副歌落在舒适区里。"
