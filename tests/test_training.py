"""零基础练声与矫正反馈自测。"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.io.audio_io import save_wav  # noqa: E402
from backend.training.coach import evaluate_attempt, training_status  # noqa: E402
from backend.training.curriculum import get_lesson  # noqa: E402


def synth(freq: float, dur: float, sr: int = 22050, noise: float = 0.002) -> np.ndarray:
    n = int(sr * dur)
    t = np.arange(n) / sr
    sig = 0.45 * np.sin(2 * np.pi * freq * t) + 0.12 * np.sin(4 * np.pi * freq * t)
    return (sig + np.random.default_rng(7).normal(0, noise, n)).astype(np.float32)


def main() -> None:
    td = ROOT / "drafts" / "selftest"
    td.mkdir(parents=True, exist_ok=True)
    st = training_status()
    assert st["total_count"] == 13
    print("[1] 课程数:", st["total_count"], "| 推荐起步:", st["recommended_lesson"])

    # 准确的 C4 长音 -> 应过关
    good = td / "train_good.wav"
    save_wav(good, synth(261.63, 5.0))
    r1 = evaluate_attempt(get_lesson("l1_sustain"), good, save=False)
    assert r1["ok"] and r1["passed"] and r1["score"] >= 70, r1
    print("[2] 准确跟唱:", r1["score"], "分, passed=", r1["passed"], "|", r1["advices"][0]["text"])

    # 偏低约 2 半音 -> 应指出偏低并建议回 L0
    low = td / "train_low.wav"
    save_wav(low, synth(261.63 * 2 ** (-2 / 12), 4.0))
    r2 = evaluate_attempt(get_lesson("l2_match"), low, save=False)
    assert not r2["passed"] and any("偏低" in a["text"] for a in r2["advices"]), r2
    print("[3] 偏低矫正:", r2["metrics"]["pitch_diff_semitones"], "半音 |", r2["advices"][0]["text"])
    print("    推荐:", r2["recommendation"])

    # 气息课「嘶——」：宽带噪声，无稳定基频也应正常评分
    breath = td / "train_breath.wav"
    rng = np.random.default_rng(3)
    env = np.ones(int(22050 * 6.0), dtype=np.float32)
    save_wav(breath, (rng.normal(0, 0.08, len(env)) * env).astype(np.float32))
    r3 = evaluate_attempt(get_lesson("l0_breath"), breath, save=False)
    assert r3["ok"], r3
    print("[4] 气息课:", r3["score"], "分, 稳定呼气", r3["metrics"]["longest_stable_sec"], "秒")
    print("ALL TRAINING PASS")


if __name__ == "__main__":
    main()
