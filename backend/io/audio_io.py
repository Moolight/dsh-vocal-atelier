"""音频统一读取：优先 soundfile，必要时走 ffmpeg 转码，输出单声道 float32。"""
from __future__ import annotations

import subprocess
import shutil
import tempfile
from pathlib import Path

import numpy as np

from ..config import FFMPEG


def _decode_with_ffmpeg(path: Path, sr: int) -> np.ndarray:
    if not (Path(FFMPEG).is_file() or shutil.which(FFMPEG)):
        raise RuntimeError(f"未找到 ffmpeg：{FFMPEG}，无法解码 {path.suffix}")
    cmd = [
        FFMPEG, "-v", "error", "-i", str(path),
        "-ac", "1", "-ar", str(sr), "-f", "f32le", "-acodec", "pcm_f32le", "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=True)
    return np.frombuffer(proc.stdout, dtype="<f4").copy()


def load_audio(path: str | Path, target_sr: int = 22050) -> tuple[np.ndarray, int]:
    """返回 (mono_float32, sample_rate)。"""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    try:
        import soundfile as sf

        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
        mono = data.mean(axis=1)
        if sr != target_sr:
            # 线性插值足够用于基频统计，避免额外依赖
            n_out = int(round(len(mono) * target_sr / sr))
            mono = np.interp(
                np.linspace(0, len(mono) - 1, n_out, dtype=np.float64),
                np.arange(len(mono), dtype=np.float64),
                mono.astype(np.float64),
            ).astype(np.float32)
            sr = target_sr
        return np.nan_to_num(mono), sr
    except Exception:
        return _decode_with_ffmpeg(path, target_sr), target_sr


def save_wav(path: str | Path, audio: np.ndarray, sr: int = 22050) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    import soundfile as sf

    sf.write(str(path), np.asarray(audio, dtype="float32"), sr, subtype="PCM_16")
    return path


def audio_duration(path: str | Path, sr: int = 22050) -> float:
    data, rate = load_audio(path, sr)
    return len(data) / rate
