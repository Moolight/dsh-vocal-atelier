"""两档采样协议与分析总入口。"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from ..io.audio_io import load_audio
from ..io.profile_store import save_profile, save_report
from ..agent_config import apply_to_protocol, load_agent_config
from .comfort import analyze_pitch
from .pitch import estimate_f0

SIMPLE_PROTOCOL = [
    {
        "id": "warmup",
        "title": "开嗓与底噪",
        "hint": "先用平时说话的音量念一句『今天天气不错』，然后安静两秒。帮软件认清你的嗓子和环境噪声。",
        "target_sec": 10,
        "kind": "speech",
    },
    {
        "id": "slide",
        "title": "滑音扫频",
        "hint": "用『啊——』从你觉得能唱出的最低音，慢慢平滑地滑到最高音，再滑回来。别喊，别急，一口气约 8 秒。",
        "target_sec": 12,
        "kind": "slide",
    },
    {
        "id": "song",
        "title": "熟悉的一句",
        "hint": "唱一首你最熟的歌的副歌，至少 4 句。不用追求完美，正常唱就行。",
        "target_sec": 60,
        "kind": "song",
    },
]

DEEP_PROTOCOL = [
    {
        "id": "warmup",
        "title": "开嗓与底噪",
        "hint": "轻声念一句话，再安静三秒。",
        "target_sec": 12,
        "kind": "speech",
    },
    {
        "id": "low_sustain",
        "title": "低音区长音",
        "hint": "用『啊』在你能轻松维持的最低音上唱 4 秒，休息 2 秒，重复三次。",
        "target_sec": 25,
        "kind": "sustain",
    },
    {
        "id": "mid_sustain",
        "title": "中音区长音",
        "hint": "用平时最自然的音高唱 4 秒长音，重复三次，注意保持音量平稳。",
        "target_sec": 25,
        "kind": "sustain",
    },
    {
        "id": "high_sustain",
        "title": "高音区长音",
        "hint": "唱你觉得『再高就吃力了』的那个音，维持 3–4 秒，重复三次；破音也没关系，如实唱。",
        "target_sec": 25,
        "kind": "sustain",
    },
    {
        "id": "scale",
        "title": "半音阶爬升",
        "hint": "从低到高一个半音一个半音往上唱『嗯』，每个音约半秒，唱到明显吃力就停。",
        "target_sec": 60,
        "kind": "scale",
    },
    {
        "id": "dynamics",
        "title": "强弱与颤音",
        "hint": "选一个舒服的中音，先轻唱渐强再渐弱，最后加一点自然颤音，各 4 秒。",
        "target_sec": 30,
        "kind": "dynamics",
    },
    {
        "id": "song_easy",
        "title": "最舒服的一首",
        "hint": "唱一段你唱着最放松的歌，主歌加副歌，约 1 分钟。",
        "target_sec": 70,
        "kind": "song",
    },
    {
        "id": "song_hard",
        "title": "最吃力的一首",
        "hint": "再唱一段平时觉得高音难顶的歌，约 1 分钟。这段专门用来定位你的换声点和危险区。",
        "target_sec": 70,
        "kind": "song",
    },
]


def get_protocol(mode: str, agent_config: dict | None = None) -> dict:
    mode = (mode or "simple").lower()
    if mode not in ("simple", "deep"):
        raise ValueError("mode 只能是 simple 或 deep")
    steps = SIMPLE_PROTOCOL if mode == "simple" else DEEP_PROTOCOL
    return apply_to_protocol({
        "mode": mode,
        "label": "简单采样" if mode == "simple" else "深度采样",
        "total_minutes": round(sum(s["target_sec"] for s in steps) / 60, 1),
        "steps": steps,
        "tips": [
            "尽量用麦克风近距离录，关掉伴奏和风扇。",
            "不用飙高音证明自己，如实唱出『开始吃力』的位置最有价值。",
            "可以分段录好后合并成一个文件导入，也可以直接实时录。",
        ],
    }, agent_config)


def build_profile(
    singer: str,
    audio_path: str | Path,
    mode: str = "simple",
    save: bool = True,
    agent_config: dict | None = None,
) -> dict:
    """从一段采样音频生成歌手声域档案。"""
    audio_path = Path(audio_path)
    cfg = (agent_config or load_agent_config()).get("analysis_agent", {})
    data, sr = load_audio(audio_path, target_sr=22050)
    times, freqs, confs = estimate_f0(
        data, sr=sr,
        fmin=float(cfg.get("fmin", 60.0)),
        fmax=float(cfg.get("fmax", 1100.0)),
        threshold=float(cfg.get("yin_threshold", 0.15)),
    )
    stats = analyze_pitch(
        times, freqs, confs, sample_rate=sr, level=mode,
        min_conf=float(cfg.get("min_conf", 0.6)),
        low_quantile=float(cfg.get("comfort_low_q", 0.08)),
        high_quantile=float(cfg.get("comfort_high_q", 0.88)),
        usable_low_quantile=float(cfg.get("usable_low_q", 0.02)),
        usable_high_quantile=float(cfg.get("usable_high_q", 0.96)),
        passaggio_search=int(cfg.get("passaggio_search", 5)),
        passaggio_sensitivity=float(cfg.get("passaggio_sensitivity", 1.0)),
        extract_timbre=bool(cfg.get("extract_timbre", True)),
    )

    profile = {
        "schema_version": 1,
        "singer": singer,
        "mode": mode,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_audio": audio_path.name,
        "source_duration_sec": round(len(data) / sr, 2),
        "analysis": stats,
        "agent_snapshot": cfg,
    }
    if save and stats.get("ok"):
        profile["profile_path"] = str(save_profile(singer, profile))
        profile["report_path"] = str(save_report(singer, profile))
    return profile
