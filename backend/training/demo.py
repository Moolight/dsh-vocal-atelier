"""零基础练声「发声示范」：真实人声采样 + 本地音高/时长处理，支持男声/女声/哼唱音色。

素材来自本机 Spark-TTS 生成的元音样本（assets/demo_voice/*.flac），不包含任何个人录音。
处理流程：音节裁切 → 基频估计 → 重采样变调 → WSOLA 保持音色的时长拉伸 → 包络。
"""
from __future__ import annotations

import io
import math
import re
import wave
from pathlib import Path

import numpy as np

from ..analysis.pitch import estimate_f0

SR = 22050
ASSET_DIR = Path(__file__).resolve().parent.parent.parent / "assets" / "demo_voice"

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

# 可选音色：男声按低八度示范（更接近男声自然音域）
VOICES = {
    "female": {"label": "女声 · 婷婷（标准音高）", "ah": "female_ah.flac", "ng": "female_ng.flac", "octave": 0},
    "male":   {"label": "男声 · 明文（低八度）", "ah": "male_ah.flac", "ng": "female_ng.flac", "octave": -1},
    "hum":    {"label": "哼唱 · 婷婷哼唱（柔和）", "ah": "female_ah.flac", "ng": "female_ng.flac", "octave": 0},
}

NOTE_SEMI = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_SRC_CACHE: dict[str, np.ndarray] = {}
_F0_CACHE: dict[str, float] = {}


def note_hz(name: str) -> float:
    m = re.match(r"([A-G])(#?)(\d)", name.strip())
    if not m:
        return 261.63
    midi = (int(m.group(3)) + 1) * 12 + NOTE_SEMI[m.group(1)] + (1 if m.group(2) else 0)
    return 440.0 * 2 ** ((midi - 69) / 12)


def _resample_to(sig: np.ndarray, sr_in: int, sr_out: int = SR) -> np.ndarray:
    if sr_in == sr_out:
        return sig.astype(np.float64)
    n = int(round(len(sig) * sr_out / sr_in))
    return np.interp(np.linspace(0, len(sig) - 1, n), np.arange(len(sig)), sig).astype(np.float64)


def _trim(sig: np.ndarray, ratio: float = 0.05) -> np.ndarray:
    if len(sig) < 256:
        return sig
    hop = 220
    n = len(sig) // hop
    env = np.sqrt(np.mean(sig[: n * hop].reshape(n, hop) ** 2, axis=1))
    active = env > max(1e-4, env.max() * ratio)
    idx = np.flatnonzero(active)
    if not len(idx):
        return sig
    a = max(0, idx[0] * hop - 200)
    b = min(len(sig), (idx[-1] + 1) * hop + 200)
    return sig[a:b]


def _load_src(voice: str, vowel: str) -> np.ndarray:
    key = f"{voice}:{vowel}"
    if key in _SRC_CACHE:
        return _SRC_CACHE[key]
    info = VOICES.get(voice, VOICES["female"])
    fname = info["ng"] if vowel == "ng" else info["ah"]
    path = ASSET_DIR / fname
    try:
        import soundfile as sf
        y, sr = sf.read(str(path), dtype="float32", always_2d=True)
        sig = y.mean(axis=1).astype(np.float64)
        sig = _resample_to(sig, sr, SR)
        sig = _trim(sig)
        peak = np.max(np.abs(sig)) or 1.0
        sig = sig / peak * 0.7
    except Exception:  # noqa: BLE001
        # 素材缺失时退回极简脉冲，保证接口不崩
        n = int(0.7 * SR)
        sig = 0.3 * np.sin(2 * np.pi * 220 * np.arange(n) / SR)
    _SRC_CACHE[key] = sig
    return sig


def _median_f0(sig: np.ndarray) -> float:
    key = f"len{len(sig)}:{int(np.sum(np.abs(sig)))}"
    if key in _F0_CACHE:
        return _F0_CACHE[key]
    if len(sig) > 2 * SR:
        seg = sig[SR: 2 * SR]
    else:
        seg = sig
    times, freqs, confs = estimate_f0(seg, sr=SR, fmin=60.0, fmax=500.0)
    v = freqs[(freqs > 0) & (confs > 0.35)]
    f0 = float(np.median(v)) if len(v) else 220.0
    if not (60 <= f0 <= 500):
        f0 = 220.0
    _F0_CACHE[key] = f0
    return f0


def _wsola(x: np.ndarray, out_len: int, frame: int = 2048, hop: int = 512) -> np.ndarray:
    """WSOLA 时长拉伸（保持音高），用于把真实元音延长到目标秒数。"""
    x = np.asarray(x, dtype=np.float64)
    if out_len <= 0:
        return np.zeros(0)
    if len(x) < frame:
        x = np.pad(x, (0, frame - len(x)))
    win = np.hanning(frame)
    out = np.zeros(out_len + frame)
    norm = np.zeros(out_len + frame)
    pos = 0
    prev_overlap = None
    while pos < out_len:
        nominal = int(round(pos * len(x) / out_len))
        nominal = min(max(0, nominal), len(x) - frame)
        if prev_overlap is not None:
            ov_len = len(prev_overlap)
            best, best_corr = nominal, -1e30
            lo = max(0, nominal - 320)
            hi = min(len(x) - frame, nominal + 320)
            for cand in range(lo, hi + 1, 16):
                corr = float(np.dot(x[cand:cand + ov_len], prev_overlap))
                if corr > best_corr:
                    best_corr, best = corr, cand
            nominal = best
        seg = x[nominal:nominal + frame] * win
        out[pos:pos + frame] += seg
        norm[pos:pos + frame] += win
        prev_overlap = x[nominal + hop: nominal + frame]
        pos += hop
    return out[:out_len] / np.maximum(norm[:out_len], 1e-3)


def _env(n: int, fade_in: float = 0.06, fade_out: float = 0.18) -> np.ndarray:
    t = np.arange(n) / SR
    dur = n / SR
    return np.clip(np.minimum(1.0, t / max(0.005, fade_in)) * np.minimum(1.0, (dur - t) / max(0.005, fade_out)), 0, 1)


def _note(voice: str, vowel: str, hz: float, dur: float, octave: int = 0) -> np.ndarray:
    """用真实人声元音生成一个目标音高、目标时长的音符。"""
    src = _load_src(voice, vowel)
    info = VOICES.get(voice, VOICES["female"])
    target = hz * (2 ** (info["octave"] if octave == 0 else 0))
    f0 = _median_f0(src)
    ratio = max(0.5, min(2.2, target / max(60.0, f0)))
    n_src = int(round(len(src) / ratio))
    shifted = np.interp(np.linspace(0, len(src) - 1, n_src), np.arange(len(src)), src)
    out_len = int(dur * SR)
    if abs(len(shifted) - out_len) > 0.02 * out_len:
        y = _wsola(shifted, out_len)
    else:
        y = shifted[:out_len]
    return y * _env(len(y), 0.05, 0.14) * 0.9


def _scale(voice: str, notes: list[str], step: float, gap: float) -> list[np.ndarray]:
    parts = []
    for i, nm in enumerate(notes):
        parts.append(_note(voice, "ah", note_hz(nm), step * 0.86))
        if i < len(notes) - 1:
            parts.append(np.zeros(int(gap * SR)))
    return parts


def _glide(voice: str, f_from: float, f_to: float, dur: float, trill: bool = False) -> np.ndarray:
    """用短音符步进 + 交叉淡化近似滑音；唇颤音再叠加约 28Hz 的断音调制。"""
    steps = 18
    seg_dur = dur / steps * 1.7
    out = np.zeros(int(dur * SR) + int(seg_dur * SR) + 8)
    for i in range(steps):
        x = i / (steps - 1)
        x = 1 - abs(2 * x - 1)  # 上行再下行
        f = f_from * (f_to / f_from) ** x
        seg = _note(voice, "ah", f, seg_dur)
        w = np.hanning(len(seg))
        start = int(i * (dur / steps) * SR)
        out[start:start + len(seg)] += seg * w
    out = out[: int(dur * SR)]
    if trill:
        t = np.arange(len(out)) / SR
        out = out * (0.35 + 0.65 * np.abs(np.sin(2 * np.pi * 27.0 * t)) ** 0.7)
    return out * _env(len(out), 0.12, 0.25)


def _breath_noise(dur: float) -> np.ndarray:
    n = int(dur * SR)
    rng = np.random.default_rng(11)
    noise = rng.normal(0, 1, n)
    nfft = 1 << int(math.ceil(math.log2(n + 2048)))
    X = np.fft.rfft(noise, nfft)
    w = 2 * np.pi * np.fft.rfftfreq(nfft, 1.0 / SR)
    w0 = 2 * np.pi * 4800
    q = 1.2
    H = (1j * w * w0 / q) / (w0 * w0 - w * w + 1j * w * w0 / q)
    hp = np.fft.irfft(X * H, nfft)[:n]
    hp /= max(1e-9, np.max(np.abs(hp)))
    t = np.arange(n) / SR
    turb = 0.88 + 0.12 * np.sin(2 * np.pi * 1.7 * t) + 0.04 * np.sin(2 * np.pi * 4.3 * t)
    return hp * 0.5 * turb * _env(n, 0.2, 0.35)


def synthesize_demo(lesson_id: str, slow: bool = False, voice: str = "female") -> tuple[bytes, str, int]:
    """返回 (wav_bytes, label, duration_ms)。voice: female | male | hum。"""
    spec = DEMO_SPECS.get(lesson_id) or DEMO_SPECS["l0_hum"]
    voice = voice if voice in VOICES else "female"
    speed = 1.4 if slow else 1.0
    kind = spec["kind"]
    parts: list[np.ndarray] = [np.zeros(int(0.15 * SR), dtype=np.float64)]

    if kind == "breath":
        parts.append(_breath_noise(spec["dur"] * speed))
    elif kind == "hum":
        dur = spec["dur"] * speed
        parts.append(_note(voice, "ng", note_hz(spec.get("note", "C4")), dur) * 0.95)
    elif kind in ("sustain", "dynamics"):
        dur = spec["dur"] * speed
        y = _note(voice, "ah", note_hz(spec.get("note", "C4")), dur)
        if kind == "dynamics":
            x = np.arange(len(y)) / len(y)
            shape = np.where(x < 0.45, 0.25 + 0.75 * x / 0.45, 1.0 - 0.75 * (x - 0.45) / 0.55)
            y = y * shape
        parts.append(y)
    elif kind == "slide":
        parts.append(_glide(voice, note_hz(spec["from"]), note_hz(spec["to"]), spec["dur"] * speed))
    elif kind == "trill":
        parts.append(_glide(voice, note_hz(spec["from"]), note_hz(spec["to"]), spec["dur"] * speed, trill=True))
    else:
        step = spec.get("step", 0.8) * speed
        gap = spec.get("gap", 0.12) * speed
        parts.extend(_scale(voice, spec["notes"], step, gap))

    audio = np.concatenate(parts)
    audio = np.clip(audio, -0.98, 0.98)
    pcm = (audio * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    vlabel = VOICES[voice]["label"]
    label = f"{spec['label']} · {vlabel}" + (" · 慢速" if slow else "")
    return buf.getvalue(), label, int(round(len(audio) / SR * 1000))
