"""图表分层加载与实时增量分析自测。"""
from __future__ import annotations

import base64
import struct
import sys

ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.analysis.chart_data import get_chart_data  # noqa: E402
from backend.analysis import realtime  # noqa: E402


def pcm(freq: float, sr: int = 16000, dur: float = 0.6) -> str:
    import math
    n = int(sr * dur)
    buf = bytearray()
    for i in range(n):
        v = 0.45 * math.sin(2 * math.pi * freq * i / sr)
        buf += struct.pack("<h", int(v * 32767))
    return base64.b64encode(bytes(buf)).decode("ascii")


def main() -> None:
    # 构造 300 秒、6000 点的内存档案
    curve = [{"t": round(i * 0.05, 3), "midi": 60 + 4 * __import__("math").sin(i / 40), "conf": 0.9}
             for i in range(6000)]
    profile = {"singer": "测试", "analysis": {
        "ok": True, "duration_sec": 300.0,
        "comfortable_midi": [56, 68],
        "passaggio": {"midi": 66},
        "timbre": {"pitch_curve": curve},
    }}
    ov = get_chart_data("测试", profile=profile)
    assert len(ov["overview"]) <= 600 and len(ov["points"]) < 400
    print("[1] overview", len(ov["overview"]), "points", len(ov["points"]), "bucket", ov["overview_bucket"], ov["window_bucket"])
    win = get_chart_data("测试", start=120, span=15, profile=profile)
    assert win["window"] == [120.0, 135.0] and win["window_stats"]["points"] > 0
    print("[2] window", win["window"], "stats", win["window_stats"])
    edge = get_chart_data("测试", start=999, span=30, profile=profile)
    assert edge["window"][0] >= 0 and edge["window"][1] <= 300.0
    print("[3] clamp", edge["window"])

    s = realtime.start(None)
    sid = s["id"]
    snap = realtime.feed(sid, pcm(261.63))      # C4
    print("[4] rt C4", snap["current"])
    assert snap["current"] and snap["current"]["note"] == "C4"
    snap = realtime.feed(sid, pcm(233.08))      # 偏低约 2 半音
    print("[5] rt low", snap["current"])
    assert snap["current"] and snap["current"]["note"] in ("A#3", "B3")
    snap = realtime.feed(sid, pcm(261.63))
    assert len(snap["buckets"]) >= 3 and snap["granularity"]["aggregate"] == "100ms 窗口"
    ended = realtime.stop(sid)
    print("[6] phrases", len(ended["phrases"]), "| granularity", ended["granularity"])
    assert len(ended["phrases"]) >= 1
    print("ALL CHART/REALTIME PASS")


if __name__ == "__main__":
    main()
