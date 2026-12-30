"""纯 numpy 的 YIN 基频估计（FFT 加速、分批处理）。

只依赖 numpy。对清亮人声足够准确；后续可选接入 parselmouth / CREPE 做交叉验证。
"""
from __future__ import annotations

import numpy as np


def _next_pow2(n: int) -> int:
    p = 1
    while p < n:
        p <<= 1
    return p


def estimate_f0(
    signal: np.ndarray,
    sr: int = 22050,
    frame_size: int = 2048,
    hop: int = 512,
    fmin: float = 60.0,
    fmax: float = 1100.0,
    threshold: float = 0.15,
    min_rms_ratio: float = 0.02,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """返回 (times, frequencies, confidence)。

    静音或不可信帧的频率为 0.0，confidence 为 0.0。
    """
    x = np.asarray(signal, dtype=np.float64)
    if len(x) < frame_size:
        return np.array([]), np.array([]), np.array([])

    W = frame_size
    nfft = _next_pow2(2 * W)  # 零填充，避免循环自相关混叠
    tau_min = max(2, int(sr / fmax))
    tau_max = min(W // 2, int(sr / fmin))
    if tau_max <= tau_min + 2:
        raise ValueError("采样率与频率范围不匹配")

    starts = np.arange(0, len(x) - W + 1, hop)
    n_frames = len(starts)
    times = (starts + W / 2) / sr
    freqs = np.zeros(n_frames, dtype=np.float64)
    confs = np.zeros(n_frames, dtype=np.float64)

    global_rms = float(np.sqrt(np.mean(x ** 2))) + 1e-12
    rms_floor = max(1e-5, global_rms * min_rms_ratio)

    batch = 256
    for b0 in range(0, n_frames, batch):
        idx = np.arange(b0, min(b0 + batch, n_frames))
        s = starts[idx][:, None] + np.arange(W)[None, :]
        frames = x[s]
        rms = np.sqrt(np.mean(frames ** 2, axis=1))
        active = rms > rms_floor
        if not np.any(active):
            continue
        fa = frames[active]

        # 零填充线性自相关 r(tau) = sum_{j=0}^{W-1} f[j] * f[j + tau]
        # 超出 W 的 f[j + tau] 视为 0，与 YIN 差分求和完全等价
        spec = np.fft.rfft(fa, n=nfft, axis=1)
        ac = np.fft.irfft(spec * np.conj(spec), n=nfft, axis=1)
        r = ac[:, : tau_max + 1]

        sq = fa ** 2
        prefix = np.concatenate([np.zeros((len(fa), 1)), np.cumsum(sq, axis=1)], axis=1)
        e0 = prefix[:, W : W + 1] - prefix[:, : tau_max + 1]
        d = e0[:, :1] + e0 - 2.0 * r
        d[:, 0] = 0.0
        d = np.maximum(d, 0.0)

        running = np.cumsum(d, axis=1)
        denom = running / np.arange(1, tau_max + 2)[None, :]
        cmndf = np.divide(d, denom, out=np.ones_like(d), where=denom > 1e-12)
        cmndf[:, :tau_min] = 1.0

        # 第一处低于阈值的局部最小（YIN 核心判据）
        below = cmndf < threshold
        local_min = below & (cmndf <= np.roll(cmndf, 1, axis=1)) & (cmndf <= np.roll(cmndf, -1, axis=1))
        local_min[:, -1] = False
        has_local = np.any(local_min, axis=1)

        best_tau = np.argmin(cmndf, axis=1)
        first_local = np.argmax(local_min, axis=1)
        tau = np.where(has_local, first_local, best_tau)
        row = np.arange(len(fa))
        val = cmndf[row, tau]
        # 阈值未达标时给低置信度，不硬判有声
        good = np.where(has_local, True, val < 0.35)

        # 抛物线插值细化 tau
        left = np.clip(tau - 1, 0, tau_max)
        right = np.clip(tau + 1, 0, tau_max)
        y0 = cmndf[row, left]
        y1 = val
        y2 = cmndf[row, right]
        curv = y0 - 2.0 * y1 + y2
        delta = np.where(np.abs(curv) > 1e-9, 0.5 * (y0 - y2) / curv, 0.0)
        delta = np.clip(delta, -0.5, 0.5)

        f_est = sr / (tau + delta + 1e-9)
        c_est = np.clip(1.0 - y1, 0.0, 1.0)
        out_idx = idx[active]
        freqs[out_idx] = np.where(good, f_est, 0.0)
        confs[out_idx] = np.where(good, c_est, c_est * 0.4)

    return times, freqs, confs
