"""实时增量演唱分析：帧级采集 → 100ms 窗口聚合 → 乐句级反馈。

粒度选择理由：
- 逐帧（~23ms）太抖、人眼与耳朵都无法据此纠音；
- 逐句（~4s）太慢，破音/跑调发生时已经过了；
- 100ms 聚合窗口既稳又能即时反馈，再往上聚成乐句给白话总结。
"""
from __future__ import annotations

import base64
import math
import time
import uuid
from collections import deque

import numpy as np

from ..agent_config import load_agent_config
from ..io.profile_store import load_profile
from .comfort import hz_to_midi, note_name
from .pitch import estimate_f0

WINDOW_SEC = 0.10       # 聚合窗口
ROLLING_SEC = 20.0      # 前端滚动时间轴保留时长
PHRASE_SEC = 4.0        # 乐句时长目标
SILENCE_GAP = 0.35      # 超过该静音判为换气/断句


class RealtimeSession:
    def __init__(self, singer: str | None = None):
        self.id = uuid.uuid4().hex[:10]
        self.singer = singer
        self.created = time.time()
        self.elapsed = 0.0
        self.buckets: deque[dict] = deque()
        self.phrases: list[dict] = []
        self._cur_phrase: list[dict] = []
        self._phrase_start = 0.0
        self._last_frame_t = 0.0
        cfg = load_profile(singer)["analysis"] if singer and load_profile(singer) else None
        self.comfort = (cfg or {}).get("comfortable_midi") or [48, 72]
        self.passaggio = ((cfg or {}).get("passaggio") or {}).get("midi")

    def _target_info(self, midi: float) -> dict:
        lo, hi = self.comfort
        center = (lo + hi) / 2
        return {
            "note": note_name(midi),
            "in_comfort": lo <= midi <= hi,
            "from_center": round(midi - center, 2),
        }

    def _phrase_summary(self, phrase: list[dict], start: float, end: float, reason: str) -> dict:
        valid = [b for b in phrase if b.get("midi") is not None]
        if not valid:
            return {"start": round(start, 2), "end": round(end, 2), "reason": reason,
                    "text": "这一句几乎没测到稳定人声，靠近麦克风再试一次。"}
        ms = [b["midi"] for b in valid]
        med = sorted(ms)[len(ms) // 2]
        spread = max(ms) - min(ms)
        std = float(np.std(ms))
        conf = sum(b["conf"] for b in valid) / len(valid)
        lo, hi = self.comfort
        ratio = sum(1 for m in ms if lo <= m <= hi) / len(ms)
        tips = []
        if med < lo:
            tips.append(f"整体偏低约 {lo - med:.1f} 半音，轻轻提一点、别压着嗓子")
        elif med > hi:
            tips.append(f"整体偏高约 {med - hi:.1f} 半音，先放松、像轻轻叹气")
        if std > 2.0:
            tips.append(f"音高起伏较大（约 {std * 100:.0f} 音分），气要匀速托住")
        if conf < 0.65:
            tips.append("部分时段发虚或断音，音量降一档更稳")
        if not tips:
            tips.append("这一句稳在舒适区里，保持这个松弛度")
        return {
            "start": round(start, 2), "end": round(end, 2), "reason": reason,
            "median_note": note_name(med), "median_midi": round(med, 1),
            "spread_semitones": round(spread, 1), "stability": round(max(0, 1 - std / 6), 2),
            "in_comfort_ratio": round(ratio, 3),
            "text": "；".join(tips[:2]) + "。",
        }

    def feed(self, pcm_b64: str, sr: int = 16000) -> dict:
        """接收一段 PCM16 单声道音频（base64），增量分析并返回当前快照。"""
        raw = base64.b64decode(pcm_b64.split(",", 1)[-1])
        if len(raw) < 2:
            return self.snapshot()
        pcm = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        if sr != 22050:
            n = int(round(len(pcm) * 22050 / sr))
            pcm = np.interp(np.linspace(0, len(pcm) - 1, n), np.arange(len(pcm)), pcm).astype(np.float32)
            sr = 22050
        ac = load_agent_config()["analysis_agent"]
        times, freqs, confs = estimate_f0(
            pcm, sr=sr,
            fmin=float(ac.get("fmin", 60.0)), fmax=float(ac.get("fmax", 1100.0)),
            threshold=float(ac.get("yin_threshold", 0.15)),
        )
        base_t = self.elapsed
        dur = len(pcm) / sr
        # 100ms 窗口聚合
        nb = max(1, int(math.ceil(dur / WINDOW_SEC)))
        for k in range(nb):
            t0, t1 = base_t + k * WINDOW_SEC, base_t + (k + 1) * WINDOW_SEC
            sel = (times >= (k * WINDOW_SEC)) & (times < ((k + 1) * WINDOW_SEC))
            if not np.any(sel):
                continue
            cf = confs[sel]
            fr = freqs[sel]
            good = (fr > 0) & (cf >= float(ac.get("min_conf", 0.6)))
            if not np.any(good):
                continue
            midis = np.array([hz_to_midi(v) for v in fr[good]])
            med = float(np.median(midis))
            std = float(np.std(midis))
            conf = float(np.mean(cf[good]))
            bucket = {
                "t": round((t0 + t1) / 2, 3), "midi": round(med, 2),
                "lo": round(float(np.min(midis)), 2), "hi": round(float(np.max(midis)), 2),
                "conf": round(conf, 2), "std": round(std, 2),
            }
            self.buckets.append(bucket)
            self._cur_phrase.append(bucket)
            if bucket["t"] - self._last_frame_t > SILENCE_GAP and self._cur_phrase:
                self.phrases.append(self._phrase_summary(
                    self._cur_phrase, self._phrase_start, bucket["t"], "停顿换气"))
                self._cur_phrase = []
                self._phrase_start = bucket["t"]
            elif self._phrase_start and bucket["t"] - self._phrase_start >= PHRASE_SEC:
                self.phrases.append(self._phrase_summary(
                    self._cur_phrase, self._phrase_start, bucket["t"], "满一乐句"))
                self._cur_phrase = []
                self._phrase_start = bucket["t"]
            self._last_frame_t = bucket["t"]
        # 滚动裁剪
        cutoff = base_t + dur - ROLLING_SEC
        while self.buckets and self.buckets[0]["t"] < cutoff:
            self.buckets.popleft()
        self.elapsed = round(base_t + dur, 3)
        if not self._phrase_start and self._cur_phrase:
            self._phrase_start = self._cur_phrase[0]["t"]
        return self.snapshot()

    def snapshot(self) -> dict:
        # 当前读数用 0.6s 短窗，换音后能立即反馈；稳定度仍由乐句统计承担
        recent = [b for b in self.buckets if b["t"] >= self.elapsed - 0.6] if self.buckets else []
        current = None
        if recent:
            ms = [b["midi"] for b in recent]
            med = sorted(ms)[len(ms) // 2]
            t = self._target_info(med)
            spread = max(ms) - min(ms)
            conf = sum(b["conf"] for b in recent) / len(recent)
            if med > self.comfort[1]:
                hint = f"高于舒适区上缘 {note_name(int(self.comfort[1]))} 约 {med - self.comfort[1]:.1f} 半音，轻轻放松"
            elif med < self.comfort[0]:
                hint = f"低于舒适区下缘 {note_name(int(self.comfort[0]))} 约 {self.comfort[0] - med:.1f} 半音，轻轻提一点"
            elif spread > 3.0:
                hint = "音高有点飘，放慢、把气托匀"
            elif conf < 0.65:
                hint = "声音发虚，别用力挤，稳住音量"
            else:
                hint = "稳在舒适区，保持"
            current = {
                "midi": round(med, 1), "note": t["note"], "hz": round(440 * 2 ** ((med - 69) / 12), 1),
                "in_comfort": t["in_comfort"], "conf": round(conf, 2),
                "spread": round(spread, 1), "hint": hint,
            }
        return {
            "ok": True, "id": self.id, "singer": self.singer,
            "elapsed": self.elapsed, "buckets": list(self.buckets),
            "current": current, "phrases": self.phrases[-12:],
            "granularity": {"sample": "≈23ms 帧", "aggregate": "100ms 窗口", "phrase": "≈4s / 停顿"},
            "comfortable": self.comfort, "passaggio": self.passaggio,
        }


SESSIONS: dict[str, RealtimeSession] = {}


def start(singer: str | None = None) -> dict:
    s = RealtimeSession(singer)
    SESSIONS[s.id] = s
    # 只保留最近 5 个会话
    while len(SESSIONS) > 5:
        SESSIONS.pop(next(iter(SESSIONS)))
    return s.snapshot()


def feed(sid: str, pcm_b64: str, sr: int = 16000) -> dict:
    s = SESSIONS.get(sid)
    if not s:
        raise KeyError("实时会话不存在或已结束，请重新开始")
    return s.feed(pcm_b64, sr)


def status(sid: str) -> dict:
    s = SESSIONS.get(sid)
    if not s:
        raise KeyError("实时会话不存在")
    return s.snapshot()


def stop(sid: str) -> dict:
    s = SESSIONS.pop(sid, None)
    if not s:
        raise KeyError("实时会话不存在")
    snap = s.snapshot()
    if s._cur_phrase:
        snap["phrases"].append(s._phrase_summary(s._cur_phrase, s._phrase_start, s.elapsed, "结束"))
    snap["stopped"] = True
    return snap
