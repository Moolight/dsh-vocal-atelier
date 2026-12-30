"""演唱提升方案与双方案对照自测。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.analysis.session import build_profile  # noqa: E402
from backend.creation.coaching import build_coaching_plan  # noqa: E402
from backend.creation.composer import ComposeRequest  # noqa: E402
from backend.creation.variants import build_variants  # noqa: E402
from tests.test_comfort import make_test_audio  # noqa: E402


def main() -> None:
    td = ROOT / "drafts" / "selftest"
    td.mkdir(parents=True, exist_ok=True)
    wav = td / "coach_sample.wav"
    make_test_audio(wav)
    profile = build_profile("方案自测", wav, mode="deep", save=False)

    plan = build_coaching_plan(profile, save=False)
    assert len(plan["actions"]) >= 5
    assert len(plan["daily_plan"]) == 5
    assert "每天 15 分钟" in plan["markdown"]
    print("[1] 提升方案:", len(plan["actions"]), "条建议,", len(plan["targets"]), "项目标")

    req = ComposeRequest(singer="方案自测", title="对照曲", style="pop", seed=7)
    v = build_variants(profile, req, save=False)
    assert v["as_is"]["melody"]["constraints"] is not None
    assert v["optimized"]["stats"]["outside_comfort"] == 0
    assert v["as_is"]["stats"]["outside_comfort"] >= 0
    assert v["comparison"]["delta_outside_comfort"] <= 0
    print("[2] 原样:", v["as_is"]["stats"])
    print("[3] 优化:", v["optimized"]["stats"])
    print("[4] 结论:", v["comparison"]["verdict"])
    print("ALL COACHING PASS")


if __name__ == "__main__":
    main()
