"""应用内独立 Agent 配置：采样引导 Agent 与报告分析 Agent，参数真实参与分析。"""
from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

from .config import SETTINGS_DIR, ensure_dirs

DEFAULT_AGENTS = {
    "sampling_agent": {
        "mode": "simple",
        "language": "zh",
        "tone": "gentle",  # gentle | professional | brief
        "step_overrides": {},  # {step_id: {title, hint, target_sec}}
        "auto_gap_detect": True,
        "target_sr": 22050,
    },
    "analysis_agent": {
        "algorithm": "yin",  # yin 已实现；pyin/crepe 为按需安装后的扩展位
        "fmin": 60.0,
        "fmax": 1100.0,
        "yin_threshold": 0.15,
        "min_conf": 0.6,
        "comfort_low_q": 0.08,
        "comfort_high_q": 0.88,
        "usable_low_q": 0.02,
        "usable_high_q": 0.96,
        "passaggio_search": 5,
        "passaggio_sensitivity": 1.0,
        "extract_timbre": True,
    },
}

TONE_PREFIX = {
    "gentle": {"zh": "放轻松，", "en": "Take it easy, "},
    "professional": {"zh": "规范动作：", "en": "Protocol: "},
    "brief": {"zh": "", "en": ""},
}


def _merge(base: dict, override: dict) -> dict:
    out = deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def config_path() -> Path:
    ensure_dirs()
    return SETTINGS_DIR / "agents.json"


def load_agent_config() -> dict:
    p = config_path()
    if not p.is_file():
        return deepcopy(DEFAULT_AGENTS)
    try:
        return _merge(DEFAULT_AGENTS, json.loads(p.read_text(encoding="utf-8")))
    except Exception:  # noqa: BLE001
        return deepcopy(DEFAULT_AGENTS)


def save_agent_config(data: dict) -> dict:
    cfg = _merge(DEFAULT_AGENTS, data)
    p = config_path()
    p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


def apply_to_protocol(protocol: dict, cfg: dict | None = None) -> dict:
    """采样 Agent 配置作用于引导协议。"""
    s = (cfg or load_agent_config()).get("sampling_agent", {})
    out = deepcopy(protocol)
    tone = s.get("tone", "gentle")
    prefix = TONE_PREFIX.get(tone, TONE_PREFIX["gentle"]).get(s.get("language", "zh"), "")
    overrides = s.get("step_overrides") or {}
    for step in out["steps"]:
        ov = overrides.get(step["id"]) or {}
        if prefix and ov.get("hint") is None:
            step["hint"] = prefix + step["hint"]
        for key in ("title", "hint", "target_sec"):
            if key in ov:
                step[key] = ov[key]
    out["agent"] = {
        "tone": tone, "language": s.get("language", "zh"),
        "auto_gap_detect": bool(s.get("auto_gap_detect", True)),
        "target_sr": s.get("target_sr", 22050),
    }
    return out
