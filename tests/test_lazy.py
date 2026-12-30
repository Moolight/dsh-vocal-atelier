"""懒人模式自测：今日推荐 + 一句话一键出歌。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.analysis.session import build_profile  # noqa: E402
from backend.lazy import one_click_compose, today_plan  # noqa: E402
from tests.test_comfort import make_test_audio  # noqa: E402


def main() -> None:
    t = today_plan()
    assert t["lesson_id"] and t["cheer"] and len(t["steps_short"]) <= 2
    print("[1] 今日懒人课:", t["lesson_id"], t["title"], "|", t["cheer"])

    td = ROOT / "drafts" / "selftest"
    wav = td / "lazy_sample.wav"
    make_test_audio(wav)
    profile = build_profile("懒人自测", wav, mode="simple", save=True)
    r = one_click_compose("懒人自测", "温柔", "懒人第一首")
    assert r["ok"] and r["budget_ok"], r.get("budget_issues")
    assert len(r["workflow"]) == 8
    print("[2] 一键出歌:", r["title"], "|", r["style"], r["key"], r["bpm"], "BPM | 预算对账", r["budget_ok"])
    print("[3] 歌词前两行:", " / ".join(r["lyrics"].splitlines()[1:3]))
    print("[4] 工程包:", r["bundle_zip"])
    print("ALL LAZY PASS")


if __name__ == "__main__":
    main()
