"""练习评估与具体矫正反馈：把一段跟唱录音变成能照着改的三条建议。"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from ..agent_config import load_agent_config
from ..analysis.comfort import hz_to_midi, midi_to_hz, note_name
from ..analysis.pitch import estimate_f0
from ..config import DATA, ensure_dirs
from ..io.audio_io import load_audio
from .curriculum import get_lesson, next_lesson

TRAINING_DIR = DATA / "training"
ATTEMPTS_DIR = TRAINING_DIR / "attempts"


def _rms_stats(signal: np.ndarray, sr: int, hop: int = 512) -> dict:
    n = (len(signal) - hop) // hop
    if n < 4:
        return {"active_ratio": 0.0, "longest_sec": 0.0, "steadiness": 0.0}
    frames = np.lib.stride_tricks.sliding_window_view(signal, hop)[::hop][:n]
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    floor = max(1e-5, float(np.max(rms)) * 0.08)
    active = rms > floor
    if not np.any(active):
        return {"active_ratio": 0.0, "longest_sec": 0.0, "steadiness": 0.0}
    idx = np.flatnonzero(active)
    longest = 0
    cur = 1
    for a, b in zip(idx[:-1], idx[1:]):
        if b - a <= 2:  # 允许 100ms 内的小断口
            cur += 1
        else:
            longest = max(longest, cur)
            cur = 1
    longest = max(longest, cur)
    vals = rms[active]
    steadiness = float(np.clip(1.0 - (np.std(vals) / (np.mean(vals) + 1e-9)), 0.0, 1.0))
    return {
        "active_ratio": round(float(np.mean(active)), 3),
        "longest_sec": round(longest * hop / sr, 2),
        "steadiness": round(steadiness, 3),
    }


def _score(part: float, full: float) -> float:
    return float(np.clip(part / full, 0.0, 1.0))


def evaluate_attempt(lesson: dict, audio_path: str | Path, save: bool = True) -> dict:
    """评估一次练习，返回分项指标、评分、具体矫正建议与推荐下一课。"""
    ac = load_agent_config()["analysis_agent"]
    data, sr = load_audio(audio_path, target_sr=22050)
    duration = len(data) / sr
    rms_info = _rms_stats(data, sr)
    target_hz = lesson.get("target_hz")
    criteria = lesson.get("criteria") or {}
    advices: list[dict] = []

    if lesson["target_type"] == "breath":
        # 气息课「嘶——」没有稳定基频，按响度连续性与平稳度评分
        run = rms_info["longest_sec"]
        steady = rms_info["steadiness"]
        score = round(35 * _score(run, 8.0) + 45 * _score(steady, 0.85) + 20 * _score(duration, 4.0))
        metrics = {
            "duration_sec": round(duration, 2),
            "longest_stable_sec": run,
            "steadiness": steady,
            "active_ratio": rms_info["active_ratio"],
        }
        if run < criteria.get("min_stable_sec", 4.0):
            advices.append({"priority": "high", "text": f"连续稳定呼气只有 {run} 秒（目标 {criteria.get('min_stable_sec', 4)} 秒）。吸气时让肚子鼓起来，吐气时匀速，别一下放光。"})
        if steady < 0.75:
            advices.append({"priority": "mid", "text": f"音量起伏有点大（平稳度 {steady:.0%}）。想象把气细细地、一条线似地送出去。"})
        passed = run >= criteria.get("min_stable_sec", 4.0) and steady >= 0.65
    else:
        times, freqs, confs = estimate_f0(
            data, sr=sr,
            fmin=float(ac.get("fmin", 60.0)), fmax=float(ac.get("fmax", 1100.0)),
            threshold=float(ac.get("yin_threshold", 0.15)),
        )
        voiced = (freqs > 0) & (confs >= float(ac.get("min_conf", 0.6)))
        if np.sum(voiced) < 15:
            return {
                "ok": False,
                "error": "几乎没测到稳定人声。请靠近麦克风、关掉伴奏，再按课程提示唱一遍；如果是气息课「嘶——」，请选择正确课程或加大一点音量。",
                "lesson_id": lesson["id"],
            }
        f = freqs[voiced]
        t = times[voiced]
        midi_f = np.array([hz_to_midi(v) for v in f])
        midi_med = float(np.median(midi_f))
        cents_from_med = (midi_f - midi_med) * 100.0
        cents_std = float(np.std(cents_from_med))
        # 瞬时跳变（>5 半音）视作破音/断音
        jumps = np.sum(np.abs(np.diff(midi_f)) > 5.0) / max(1, len(midi_f) - 1)
        break_ratio = float(np.clip((1.0 - np.mean(voiced)) * 0.6 + jumps * 2.0, 0.0, 1.0))

        # 最长稳定段
        stable = np.abs(cents_from_med) < 50.0
        idx = np.flatnonzero(stable)
        longest = 0.0
        if len(idx):
            start = prev = idx[0]
            for j in idx[1:]:
                if t[j] - t[prev] > 0.25:
                    longest = max(longest, t[prev] - t[start])
                    start = j
                prev = j
            longest = max(longest, t[prev] - t[start])

        if target_hz:
            target_midi = hz_to_midi(target_hz)
            diff_midi = midi_med - target_midi
            mean_abs_cents = abs(diff_midi) * 100.0
        else:
            target_midi = midi_med
            diff_midi = 0.0
            mean_abs_cents = float(np.mean(np.abs(cents_from_med)))

        pitch_score = 1.0 - _score(mean_abs_cents, 60.0)
        steady_score = 1.0 - _score(cents_std, 70.0)
        breath_score = 1.0 - break_ratio
        full_score = _score(longest, max(3.0, criteria.get("min_stable_sec", 3.0)))
        score = int(round(100 * (0.30 * pitch_score + 0.30 * steady_score + 0.20 * breath_score + 0.20 * full_score)))

        metrics = {
            "duration_sec": round(duration, 2),
            "detected_note": note_name(midi_med),
            "detected_hz": round(midi_to_hz(midi_med), 1),
            "target_note": lesson.get("target_note"),
            "pitch_diff_semitones": round(diff_midi, 2),
            "mean_abs_cents": round(mean_abs_cents, 1),
            "cents_std": round(cents_std, 1),
            "break_ratio": round(break_ratio, 3),
            "longest_stable_sec": float(round(longest, 2)),
            "voiced_frames": int(np.sum(voiced)),
        }

        # 白话、可执行的矫正建议（按影响排序）
        if target_hz and abs(diff_midi) >= 0.35:
            direction = "偏高" if diff_midi > 0 else "偏低"
            fix = "先听标准音，再轻轻放松一点、像轻轻叹气那样落下来" if diff_midi > 0 else "先听标准音，再轻轻提一点笑肌、别压着嗓子"
            advices.append({"priority": "high", "text":
                f"整体比目标音 {lesson['target_note']} {direction} 约 {abs(diff_midi):.1f} 个半音（{mean_abs_cents:.0f} 音分）。{fix}。"})
        elif mean_abs_cents > criteria.get("max_mean_abs_cents", 45):
            advices.append({"priority": "high", "text":
                f"音准偏差约 {mean_abs_cents:.0f} 音分。别急着唱整句，先点标准音听两遍再单音跟唱。"})
        if cents_std > criteria.get("max_cents_std", 45):
            advices.append({"priority": "mid", "text":
                f"音高抖动约 {cents_std:.0f} 音分，声音有点飘。多半是气息托不住，回去练一次「嘶——」，再放慢重唱。"})
        if break_ratio > criteria.get("max_break_ratio", 0.30):
            advices.append({"priority": "mid", "text":
                f"约 {break_ratio * 100:.0f}% 的时间出现断音或破音。别用劲挤，音量降一档、把气口留够。"})
        if longest < criteria.get("min_stable_sec", 0):
            advices.append({"priority": "low", "text":
                f"最长只稳住 {longest:.1f} 秒（目标 {criteria['min_stable_sec']} 秒）。先把一口气放长，再连成句。"})

        passed = (
            bool(mean_abs_cents <= criteria.get("max_mean_abs_cents", 999)
                 and cents_std <= criteria.get("max_cents_std", 999)
                 and break_ratio <= criteria.get("max_break_ratio", 1.0)
                 and longest >= criteria.get("min_stable_sec", 0))
        )

    if passed:
        advices.insert(0, {"priority": "ok", "text": f"这一课过关了（{score} 分）！可以进入下一课，也可以再录一遍把分数刷得更稳。"})
    elif not advices:
        advices.append({"priority": "mid", "text": "还没达到本课判据，建议重听标准音、放慢速度再录一次。"})

    recommendation = _recommend(lesson, passed, metrics)
    result = {
        "ok": True,
        "lesson_id": lesson["id"], "lesson_title": lesson["title"], "level": lesson["level"],
        "score": int(score), "passed": bool(passed), "metrics": metrics,
        "advices": advices[:4], "criteria": criteria,
        "recommendation": recommendation,
        "practiced_at": datetime.now(timezone.utc).isoformat(),
    }
    if save:
        ensure_dirs()
        ATTEMPTS_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = ATTEMPTS_DIR / f"{lesson['id']}_{ts}.json"
        path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        result["attempt_path"] = str(path)
        _update_progress(result)
    return result


def _recommend(lesson: dict, passed: bool, metrics: dict) -> dict:
    if passed:
        nxt = next_lesson(lesson["id"])
        return {"lesson_id": nxt["id"] if nxt else None,
                "reason": "完成本课，继续下一课。" if nxt else "全部课程完成！现在去做「简单采样」，生成你的声域档案吧。"}
    if metrics.get("cents_std", 0) > 55 or metrics.get("break_ratio", 0) > 0.4:
        return {"lesson_id": "l0_breath", "reason": "气息和稳定度是地基，先回 L0 练「嘶——」与放松。"}
    if metrics.get("pitch_diff_semitones") and abs(metrics["pitch_diff_semitones"]) > 0.8:
        return {"lesson_id": "l0_hum", "reason": "先回 L0 用闭口哼鸣找到最轻松的中音，别硬追高度。"}
    return {"lesson_id": lesson["id"], "reason": "本课再录一次，按上面的建议微调后再过关。"}


def _update_progress(result: dict) -> None:
    path = TRAINING_DIR / "progress.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"best": {}, "attempts": []}
    lid = result["lesson_id"]
    prev = data["best"].get(lid, {"score": -1})
    if result["score"] >= prev.get("score", -1):
        data["best"][lid] = {
            "score": result["score"], "passed": result["passed"],
            "practiced_at": result["practiced_at"], "metrics": result["metrics"],
        }
    data["attempts"].append({
        "lesson_id": lid, "score": result["score"], "passed": result["passed"],
        "practiced_at": result["practiced_at"],
    })
    data["attempts"] = data["attempts"][-300:]
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def training_status() -> dict:
    """课程列表 + 当前进度 + 推荐下一课。"""
    from .curriculum import get_curriculum

    ensure_dirs()
    progress_path = TRAINING_DIR / "progress.json"
    data = json.loads(progress_path.read_text(encoding="utf-8")) if progress_path.is_file() else {"best": {}, "attempts": []}
    lessons = get_curriculum()["lessons"]
    completed = {lid for lid, v in data["best"].items() if v.get("passed")}
    recommended = next((x["id"] for x in lessons if x["id"] not in completed), lessons[0]["id"])
    return {
        "levels": get_curriculum()["levels"],
        "lessons": lessons,
        "best": data["best"],
        "attempts": data["attempts"][-30:],
        "completed_count": len(completed),
        "total_count": len(lessons),
        "recommended_lesson": recommended,
    }
