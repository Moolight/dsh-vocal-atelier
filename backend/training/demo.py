"""零基础练声「发声示范」本地合成引擎（纯离线、零音频素材依赖）。

每课给出一段可直接听的示范：怎么吐气、怎么哼、怎么发「啊」、滑音/唇颤音/音阶怎么走。
使用简单源-滤波器（谐波 + 元音共振峰）合成，不冒充真人，但清楚展示节奏、包络与音高走向。
"""
from __future__ import annotations

import io
import math
import wave

import numpy as np

SR = 22050

# 每课示范规格：kind / 目标音 / 时长 / 说明
DEMO_SPECS = {
    "l0_breath":    {"kind": "breath",  "dur": 7.0, "label": "「嘶——」匀速呼气 7 秒，别忽强忽弱"},
    "l0_relax":     {"kind": "hum",     "dur": 4.5, "note": "C4", "label": "「嗯——」闭口放松，感受鼻梁震动"},
    "l0_hum":       {"kind": "hum",     "dur": 4.0, "note": "C4", "label": "「嗯——」跟着中音轻轻哼"},
    "l1_sustain":   {"kind": "sustain", "dur": 4.5, "note": "C4", "label": "「啊——」平直 4.5 秒，尾音不塌"},
    "l1_slide":     {"kind": "slide",   "dur": 5.0, "from": "A3", "to": "C4", "label": "「嗯」从 A3 平滑滑到 C4 再滑回"},
    "l1_scale5":    {"kind": "scale",   "notes": ["C4", "D4", "E4", "G4", "A4"], "step": 0.85, "label": "五声音阶 C4-D4-E4-G4-A4，每音约 1 拍"},
    "l1_dynamics":  {"kind": "dynamics","dur": 6.0, "note": "C4", "label": "「啊」轻→响→轻，音高保持不动"},
    "l2_match":     {"kind": "sustain", "dur": 3.5, "note": "C4", "label": "先听 C4 标准音，再轻轻跟唱"},
    "l2_interval":  {"kind": "scale",   "notes": ["C4", "E4", "C4", "E4"], "step": 1.1, "label": "三度跳进 C4→E4，别冲高也别塌"},
    "l2_passaggio": {"kind": "trill",   "dur": 5.0, "from": "A3", "to": "D4", "label": "唇颤音「嘟噜」从 A3 滑到 D4，放轻过换声点"},
    "l3_phrase":    {"kind": "phrase",  "notes": ["C4", "E4", "G4", "E4"], "step": 0.7, "gap": 0.35, "label": "一句四音 + 中间换气口"},
    "l3_rhythm":    {"kind": "phrase",  "notes": ["C4", "C4", "D4", "E4", "G4"], "step": 0.5, "gap": 0.25, "label": "均匀节拍 + 清楚字头"},
    "l3_song":      {"kind": "scale",   "notes": ["C4", "D4", "E4", "G4", "A4", "G4", "E4", "C4"], "step": 0.65, "label": "一段完整乐句示范，注意句尾收稳"},
}

NOTE_SEMI = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def note_hz(name: str) -> float:
    m = __import__("re").match(r"([A-G])(#?)(\d)", name.strip())
    if not m:
        return 261.63
    midi = (int(m.group(3)) + 1) * 12 + NOTE_SEMI[m.group(1)] + (1 if m.group(2) else 0)
    return 440.0 * 2 ** ((midi - 69) / 12)


def _voiced(freq: np.ndarray | float, vowel: str = "ah") -> np.ndarray:
    """谐波叠加 + 元音共振峰加权，生成柔和的人声类比音色。"""
    t = np.arange(len(freq)) / SR
    f = np.asarray(freq, dtype=np.float64)
    # 共振峰 (F1,F2,F3)
    formants = {"ah": (730, 1090, 2440), "hum": (280, 870, 2240), "ee": (270, 2290, 3010)}[vowel]
    out = np.zeros(len(f), dtype=np.float64)
    phase = np.cumsum(2 * np.pi * f / SR)
    for k in range(1, 17):
        hz = k * 260.0
        if hz > 6000:
            break
        amp = 0.0
        for fi, bw in zip(formants, (110, 150, 220)):
            amp += 1.0 / (1.0 + ((hz - fi) / bw) ** 2)
        amp /= (k ** 0.75)
        out += amp * np.sin(k * phase)
    out /= max(1e-6, np.max(np.abs(out)))
    # 轻微自然气息，避免纯电子感
    rng = np.random.default_rng(7)
    out += rng.normal(0, 0.012, len(out))
    return out * 0.62


def _env(n: int, fade_in: float = 0.09, fade_out: float = 0.24) -> np.ndarray:
    t = np.arange(n) / SR
    e = np.minimum(1.0, t / max(0.01, fade_in)) * np.minimum(1.0, (n / SR - t) / max(0.01, fade_out))
    return np.clip(e, 0, 1)


def _shape(t: np.ndarray, dur: float, kind: str) -> np.ndarray:
    if kind == "dynamics":
        x = t / dur
        return np.where(x < 0.45, 0.28 + 0.72 * x / 0.45, 1.0 - 0.72 * (x - 0.45) / 0.55)
    return np.ones_like(t)


def synthesize_demo(lesson_id: str, slow: bool = False) -> tuple[bytes, str, int]:
    """返回 (wav_bytes, label, duration_ms)。slow=True 时整体拉长 1.4 倍。"""
    spec = DEMO_SPECS.get(lesson_id) or DEMO_SPECS["l0_hum"]
    speed = 1.4 if slow else 1.0
    kind = spec["kind"]
    parts: list[np.ndarray] = []

    def lead_silence(sec: float = 0.15) -> np.ndarray:
        return np.zeros(int(sec * SR), dtype=np.float64)

    def trill(f0: float, f1: float, dur: float, vowel: str = "hum") -> np.ndarray:
        n = int(dur * SR)
        t = np.arange(n) / SR
        x = t / dur
        tri = 1 - np.abs(2 * x - 1)  # 上行再下行
        f = f0 * (f1 / f0) ** tri
        sig = _voiced(f, vowel)
        mod = 0.75 + 0.25 * np.sin(2 * np.pi * 6.5 * t)  # 唇颤音振幅调制
        return sig * mod * _env(n, 0.15, 0.25)

    if kind == "breath":
        dur = spec["dur"] * speed
        n = int(dur * SR)
        rng = np.random.default_rng(11)
        noise = rng.normal(0, 1, n)
        # 简单一阶低通+高通，形成柔和「嘶」气声
        lp = np.convolve(noise, np.ones(9) / 9, mode="same")
        hp = lp - np.convolve(lp, np.ones(90) / 90, mode="same")
        hp /= max(1e-6, np.max(np.abs(hp)))
        parts = [lead_silence(0.2), hp * 0.42 * _env(n, 0.25, 0.35) * _shape(np.arange(n) / SR, dur, "steady")]
    elif kind == "hum":
        dur = spec["dur"] * speed
        n = int(dur * SR)
        f = np.full(n, note_hz(spec.get("note", "C4")))
        parts = [lead_silence(0.2), _voiced(f, "hum") * _env(n) * 0.8]
    elif kind in ("sustain", "dynamics"):
        dur = spec["dur"] * speed
        n = int(dur * SR)
        f = np.full(n, note_hz(spec.get("note", "C4")))
        parts = [lead_silence(0.2), _voiced(f, "ah") * _env(n) * _shape(np.arange(n) / SR, dur, kind)]
    elif kind == "slide":
        dur = spec["dur"] * speed
        parts = [lead_silence(0.2), trill(note_hz(spec["from"]), note_hz(spec["to"]), dur, "hum")]
    elif kind == "trill":
        dur = spec["dur"] * speed
        parts = [lead_silence(0.2), trill(note_hz(spec["from"]), note_hz(spec["to"]), dur, "hum")]
    else:  # scale / phrase
        step = spec.get("step", 0.8) * speed
        gap = spec.get("gap", 0.12) * speed
        for i, nm in enumerate(spec["notes"]):
            n = int(step * SR)
            f = np.full(n, note_hz(nm))
            parts.append(_voiced(f, "ah") * _env(n, 0.05, 0.12) * 0.82)
            if i < len(spec["notes"]) - 1:
                parts.append(np.zeros(int(gap * SR)))
        parts.insert(0, lead_silence(0.2))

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
