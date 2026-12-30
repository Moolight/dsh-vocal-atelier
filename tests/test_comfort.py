"""合成音频自测：验证基频精度与舒适区统计。"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.analysis.comfort import hz_to_midi
from backend.analysis.pitch import estimate_f0
from backend.analysis.session import build_profile, get_protocol
from backend.io.audio_io import save_wav


def make_test_audio(path: Path, sr: int = 22050) -> None:
    rng = np.random.default_rng(42)
    segments = [(220.0, 2.0), (261.63, 2.0), (329.63, 2.0), (392.0, 2.0), (440.0, 1.0)]
    parts = []
    for freq, dur in segments:
        n = int(sr * dur)
        t = np.arange(n) / sr
        vib = 1.0 + 0.002 * np.sin(2 * np.pi * 5.0 * t)
        phase = 2 * np.pi * np.cumsum(freq * vib) / sr
        sig = (0.5 * np.sin(phase) + 0.18 * np.sin(2 * phase) + 0.07 * np.sin(3 * phase))
        sig += rng.normal(0, 0.002, n)
        parts.append(sig.astype(np.float32))
        parts.append(np.zeros(int(sr * 0.15), dtype=np.float32))
    save_wav(path, np.concatenate(parts), sr)


def test_f0_accuracy() -> None:
    sr = 22050
    t = np.arange(int(sr * 2.0)) / sr
    sig = (0.4 * np.sin(2 * np.pi * 261.63 * t) + 0.1 * np.sin(4 * np.pi * 261.63 * t)).astype(np.float32)
    times, freqs, confs = estimate_f0(sig, sr=sr)
    valid = freqs > 0
    assert np.sum(valid) > 50, "未检出有效基频"
    med = float(np.median(freqs[valid]))
    err_cents = abs(hz_to_midi(med) - hz_to_midi(261.63)) * 100
    print(f"F0 median={med:.2f} Hz, error={err_cents:.2f} cent, voiced={np.sum(valid)}/{len(freqs)}")
    assert err_cents < 20, f"基频误差过大：{err_cents:.2f} cent"


def test_profile_pipeline() -> None:
    # 沙箱下系统临时目录权限异常，统一落在项目 drafts/selftest
    td = ROOT / "drafts" / "selftest"
    td.mkdir(parents=True, exist_ok=True)
    wav = td / "sample.wav"
    make_test_audio(wav)
    profile = build_profile("测试歌手", wav, mode="deep", save=False)
    a = profile["analysis"]
    assert a["ok"], a.get("error")
    print("舒适区:", a["comfortable_range"], "| 可用区:", a["usable_range"])
    print("推荐调性:", [k["key"] for k in a["recommended_keys"]])
    print("换声点:", a["passaggio"])
    print("摘要:", a["summary"])
    assert "E4" in a["per_note"] and "G4" in a["per_note"]
    assert a["per_note"]["E4"]["label"] == "舒适"
    assert len(a["recommended_keys"]) == 5
    assert a["timbre"] is not None and len(a["timbre"]["pitch_curve"]) > 0


def test_protocols() -> None:
    simple = get_protocol("simple")
    deep = get_protocol("deep")
    assert simple["total_minutes"] < deep["total_minutes"]
    print("简单采样:", simple["total_minutes"], "分钟 /", len(simple["steps"]), "步")
    print("深度采样:", deep["total_minutes"], "分钟 /", len(deep["steps"]), "步")


if __name__ == "__main__":
    test_f0_accuracy()
    test_profile_pipeline()
    test_protocols()
    print("ALL PASS")
