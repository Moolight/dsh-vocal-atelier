"""零基础练声「发声示范」本地合成引擎（纯离线、零音频素材依赖）。

每课给出一段可直接听的示范：怎么吐气、怎么哼、怎么发「啊」、滑音/唇颤音/音阶怎么走。
使用声门脉冲源 + 元音共振峰滤波 + 气息噪声 + 轻微颤音/抖动，接近真人发声的质感
（仍是本地合成，不冒充真人录音）。
"""
from __future__ import annotations

import io
import math
import re
import wave

import numpy as np

SR = 22050

DEMO_SPECS = {
    "l0_breath":    {"kind": "breath",  "dur": 7.0, "label": "「嘶——」匀速呼气 7 秒，别忽强忽弱"},
    "l0_relax":     {"kind": "hum",     "dur": 4.5, "note": "C4", "label": "「嗯——」闭口放松，感受鼻梁震动"},
    "l0_hum":       {"kind": "hum",     "dur": 4.0, "note": "C4", "label": "「嗯——」跟着中音轻轻哼"},
    "l1_sustain":   {"kind": "sustain", "dur": 4.5, "note": "C4", "label": "「啊——」平直 4.5 秒，尾音不塌"},
    "l1_slide":     {"kind": "slide",   "dur": 5.0, "from": "A3", "to": "C4", "label": "「啊」从 A3 平滑滑到 C4 再滑回"},
    "l1_scale5":    {"kind": "scale",   "notes": ["C4", "D4", "E4", "G4", "A4"], "step": 0.85, "label": "五声音阶 C4-D4-E4-G4-A4，每音约 1 拍"},
    "l1_dynamics":  {"kind": "dynamics","dur": 6.0, "note": "C4", "label": "「啊」轻→响→轻，音高保持不动"},
    "l2_match":     {"kind": "sustain", "dur": 3.5, "note": "C4", "label": "「啊」在 C4 上唱稳，先听后跟"},
    "l2_interval":  {"kind": "scale",   "notes": ["C4", "E4", "C4", "E4"], "step": 1.1, "label": "三度跳进 C4→E4，别冲高也别塌"},
    "l2_passaggio": {"kind": "trill",   "dur": 5.0, "from": "A3", "to": "D4", "label": "唇颤音「嘟噜」从 A3 滑到 D4，放轻过换声点"},
    "l3_phrase":    {"kind": "phrase",  "notes": ["C4", "E4", "G4", "E4"], "step": 0.7, "gap": 0.35, "label": "一句四音 + 中间换气口"},
    "l3_rhythm":    {"kind": "phrase",  "notes": ["C4", "C4", "D4", "E4", "G4"], "step": 0.5, "gap": 0.25, "label": "均匀节拍 + 清楚字头"},
    "l3_song":      {"kind": "scale",   "notes": ["C4", "D4", "E4", "G4", "A4", "G4", "E4", "C4"], "step": 0.65, "label": "一段完整乐句示范，注意句尾收稳"},
}

NOTE_SEMI = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}

# 元音共振峰 (频率 Hz, 带宽 Hz, 增益)
FORMS = {
    "a": [(800, 110, 1.0), (1150, 130, 0.45), (2600, 180, 0.18), (3500, 200, 0.07)],
    "e": [(500, 80, 1.0), (1800, 120, 0.45), (2600, 160, 0.25), (3500, 180, 0.12)],
    "i": [(300, 70, 1.0), (2300, 120, 0.45), (3000, 160, 0.25)],
    "o": [(500, 80, 1.0), (900, 100, 0.55), (2500, 160, 0.20)],
    "u": [(350, 70, 1.0), (700, 100, 0.45), (2400, 160, 0.15)],
    "hum": [(280, 80, 1.0), (900, 110, 0.22), (2200, 160, 0.06)],
    "lip": [(350, 90, 1.0), (800, 120, 0.35), (2400, 160, 0.08)],
}


def note_hz(name: str) -> float:
    m = re.match(r"([A-G])(#?)(\d)", name.strip())
    if not m:
        return 261.63
    midi = (int(m.group(3)) + 1) * 12 + NOTE_SEMI[m.group(1)] + (1 if m.group(2) else 0)
    return 440.0 * 2 ** ((midi - 69) / 12)


def _resonator_bank(src: np.ndarray, formants: list[tuple[float, float, float]]) -> np.ndarray:
    """用频域模拟带通谐振器组实现元音共振峰（快速、稳定）。"""
    n = len(src)
    nfft = 1 << int(math.ceil(math.log2(max(2048, n + 4096))))
    X = np.fft.rfft(src, nfft)
    w = 2 * np.pi * np.fft.rfftfreq(nfft, 1.0 / SR)
    out = np.zeros_like(X, dtype=np.complex128)
    for f, bw, gain in formants:
        w0 = 2 * np.pi * f
        q = max(1.0, f / bw)
        # 二阶模拟带通 H(s)= (s*w0/Q)/(s^2 + s*w0/Q + w0^2)
        H = (1j * w * w0 / q) / (w0 * w0 - w * w + 1j * w * w0 / q)
        out += gain * X * H
    y = np.fft.irfft(out, nfft)[:n]
    # 留一点原始低频厚度，避免过于电子
    y = y + 0.06 * src
    peak = np.max(np.abs(y))
    return y / (peak + 1e-9)


def _voice(f0: np.ndarray, vowel: str = "a", breath: float = 0.05,
           vibrato: float = 0.006, jitter: float = 0.0035,
           shimmer: float = 0.035, seed: int = 42) -> np.ndarray:
    """声门脉冲源 + 元音共振峰 + 气息。f0 为逐采样基频数组（Hz）。"""
    n = len(f0)
    rng = np.random.default_rng(seed)
    t = np.arange(n) / SR
    # 延迟进入的自然颤音
    vib_env = np.clip((t - 0.25) / 0.6, 0, 1)
    f = f0 * (1 + vibrato * vib_env * np.sin(2 * np.pi * 5.4 * t + 0.6 * np.sin(2 * np.pi * 0.37 * t)))
    # 轻微音高抖动（缓慢随机）
    jn = np.convolve(rng.normal(0, 1, n), np.ones(48) / 48, mode="same")
    f = f * (1 + jitter * jn)
    # 逐采样相位累积（避免相位跳变）
    phase = np.cumsum(f) / SR
    frac = phase % 1.0
    # Rosenberg 声门波（开相 + 闭相），再求导得到声门微分源
    oq = 0.62          # 开商
    closing = 0.16
    flow = np.zeros(n)
    m1 = frac < oq
    flow[m1] = 0.5 * (1 - np.cos(np.pi * frac[m1] / oq))
    m2 = (frac >= oq) & (frac < oq + closing)
    flow[m2] = np.cos(np.pi * (frac[m2] - oq) / (2 * closing))
    # 声门微分源偏亮，混入一部分原始声门波让音色更暖、更像人声
    src = 0.6 * np.diff(flow, prepend=0.0) + 0.4 * flow
    # 幅度微颤（shimmer）与气息噪声（声门漏气）
    amp_mod = 1 + shimmer * np.convolve(rng.normal(0, 1, n), np.ones(64) / 64, mode="same")
    asp = rng.normal(0, 1, n) * breath
    # 气息噪声稍微高通，贴近气流声
    asp = asp - np.convolve(asp, np.ones(16) / 16, mode="same")
    src = src / (np.std(src) + 1e-9) * 0.16
    src = (src + asp * 0.35) * amp_mod
    y = _resonator_bank(src, FORMS.get(vowel, FORMS["a"]))
    y = np.convolve(y, np.array([0.25, 0.5, 0.25]), mode="same")
    # 哼鸣/唇颤音做低通，减少齿音感
    if vowel in ("hum", "lip"):
        y = np.convolve(y, np.ones(5) / 5, mode="same")
    return y


def _env(n: int, fade_in: float = 0.07, fade_out: float = 0.22) -> np.ndarray:
    t = np.arange(n) / SR
    dur = n / SR
    e = np.minimum(1.0, t / max(0.01, fade_in)) * np.minimum(1.0, (dur - t) / max(0.01, fade_out))
    return np.clip(e, 0, 1)


def _shape(t: np.ndarray, dur: float, kind: str) -> np.ndarray:
    if kind == "dynamics":
        x = t / dur
        return np.where(x < 0.45, 0.28 + 0.72 * x / 0.45, 1.0 - 0.72 * (x - 0.45) / 0.55)
    return np.ones_like(t)


def _glide(f0: float, f1: float, dur: float, vowel: str = "a", trill: bool = False) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = t / dur
    tri = 1 - np.abs(2 * x - 1)  # 上行再下行
    f = f0 * (f1 / f0) ** tri
    y = _voice(f, vowel, breath=0.07 if not trill else 0.12, vibrato=0.004 if not trill else 0.0)
    if trill:
        # 唇颤音：约 28Hz 的断音调制 + 少量气声
        y = y * (0.45 + 0.55 * np.abs(np.sin(2 * np.pi * 28.0 * t)) ** 0.7)
    return y * _env(n, 0.12, 0.25)


def _breath_noise(dur: float) -> np.ndarray:
    n = int(dur * SR)
    rng = np.random.default_rng(11)
    noise = rng.normal(0, 1, n)
    # 用频域带通模拟「嘶」的 3-7kHz 气流
    nfft = 1 << int(math.ceil(math.log2(n + 2048)))
    X = np.fft.rfft(noise, nfft)
    w = 2 * np.pi * np.fft.rfftfreq(nfft, 1.0 / SR)
    w0 = 2 * np.pi * 4800
    q = 1.2
    H = (1j * w * w0 / q) / (w0 * w0 - w * w + 1j * w * w0 / q)
    hp = np.fft.irfft(X * H, nfft)[:n]
    hp /= max(1e-9, np.max(np.abs(hp)))
    # 轻微气流起伏，避免像白噪声
    t = np.arange(n) / SR
    turb = 0.88 + 0.12 * np.sin(2 * np.pi * 1.7 * t) + 0.04 * np.sin(2 * np.pi * 4.3 * t)
    return hp * 0.5 * turb * _env(n, 0.25, 0.4)


def synthesize_demo(lesson_id: str, slow: bool = False) -> tuple[bytes, str, int]:
    """返回 (wav_bytes, label, duration_ms)。slow=True 时整体拉长 1.4 倍。"""
    spec = DEMO_SPECS.get(lesson_id) or DEMO_SPECS["l0_hum"]
    speed = 1.4 if slow else 1.0
    kind = spec["kind"]
    parts: list[np.ndarray] = [np.zeros(int(0.18 * SR), dtype=np.float64)]

    if kind == "breath":
        parts.append(_breath_noise(spec["dur"] * speed))
    elif kind == "hum":
        dur = spec["dur"] * speed
        n = int(dur * SR)
        f = np.full(n, note_hz(spec.get("note", "C4")))
        parts.append(_voice(f, "hum", breath=0.03, vibrato=0.004) * _env(n, 0.1, 0.25) * 0.7)
    elif kind in ("sustain", "dynamics"):
        dur = spec["dur"] * speed
        n = int(dur * SR)
        f = np.full(n, note_hz(spec.get("note", "C4")))
        parts.append(_voice(f, "a", breath=0.055, vibrato=0.006) * _env(n) * _shape(np.arange(n) / SR, dur, kind) * 0.9)
    elif kind == "slide":
        parts.append(_glide(note_hz(spec["from"]), note_hz(spec["to"]), spec["dur"] * speed, "a"))
    elif kind == "trill":
        parts.append(_glide(note_hz(spec["from"]), note_hz(spec["to"]), spec["dur"] * speed, "lip", trill=True))
    else:  # scale / phrase
        step = spec.get("step", 0.8) * speed
        gap = spec.get("gap", 0.12) * speed
        for i, nm in enumerate(spec["notes"]):
            n = int(step * SR)
            f = np.full(n, note_hz(nm))
            parts.append(_voice(f, "a", breath=0.05, vibrato=0.005) * _env(n, 0.05, 0.12) * 0.8)
            if i < len(spec["notes"]) - 1:
                parts.append(np.zeros(int(gap * SR)))

    audio = np.concatenate(parts)
    audio = np.clip(audio, -0.98, 0.98)
    pcm = (audio * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    label = spec["label"] + (" · 慢速" if slow else "")
    return buf.getvalue(), label, int(round(len(audio) / SR * 1000))
