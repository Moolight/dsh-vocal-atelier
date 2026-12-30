"""环境检测与双 Agent 配置生效自测。"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.agent_config import (  # noqa: E402
    DEFAULT_AGENTS,
    apply_to_protocol,
    load_agent_config,
    save_agent_config,
)
from backend.analysis.session import build_profile, get_protocol  # noqa: E402
from backend.setup import check_environment  # noqa: E402
from tests.test_comfort import make_test_audio  # noqa: E402


def main() -> None:
    env = check_environment()
    keys = [c["key"] for c in env["components"]]
    assert set(keys) == {"runtime", "ffmpeg", "whisper_small", "whisper_medium", "comfy"}, keys
    print("[1] 环境组件:", [(c["key"], c["ready"]) for c in env["components"]])

    original = copy.deepcopy(load_agent_config())
    try:
        cfg = copy.deepcopy(DEFAULT_AGENTS)
        cfg["sampling_agent"]["tone"] = "professional"
        cfg["sampling_agent"]["step_overrides"] = {"warmup": {"title": "自定义热身步骤"}}
        p = apply_to_protocol(get_protocol("simple"), cfg)
        assert p["steps"][0]["title"] == "自定义热身步骤"
        assert p["steps"][1]["hint"].startswith("规范动作：")
        print("[2] 采样 Agent 引导改写生效:", p["steps"][0]["title"])

        td = ROOT / "drafts" / "selftest"
        wav = td / "agent_sample.wav"
        make_test_audio(wav)
        base = build_profile("Agent自测", wav, mode="simple", save=False, agent_config=cfg)
        strict = copy.deepcopy(cfg)
        strict["analysis_agent"]["min_conf"] = 0.85
        strict["analysis_agent"]["comfort_high_q"] = 0.70
        changed = build_profile("Agent自测", wav, mode="simple", save=False, agent_config=strict)
        print("[3] 分析 Agent 默认有效帧:", base["analysis"]["voiced_frames"],
              "严格阈值后:", changed["analysis"]["voiced_frames"],
              "| 舒适区:", base["analysis"]["comfortable_range"], "->", changed["analysis"]["comfortable_range"])
        assert changed["analysis"]["voiced_frames"] <= base["analysis"]["voiced_frames"]
        assert changed["agent_snapshot"]["comfort_high_q"] == 0.70

        # 写盘/读盘往返
        save_agent_config(strict)
        assert load_agent_config()["analysis_agent"]["comfort_high_q"] == 0.70
        print("[4] 配置持久化往返 OK")
    finally:
        save_agent_config(original)
    print("ALL SETUP & AGENT PASS")


if __name__ == "__main__":
    main()
