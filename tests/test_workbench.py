"""分部件重生成与原伴奏模式自测。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.analysis.session import build_profile  # noqa: E402
from backend.creation.abc_tools import parse_abc  # noqa: E402
from backend.creation.arranger import build_arrangement  # noqa: E402
from backend.creation.composer import ComposeRequest, generate_melody  # noqa: E402
from backend.creation.workbench import regenerate_part  # noqa: E402
from tests.test_comfort import make_test_audio  # noqa: E402


def main() -> None:
    td = ROOT / "drafts" / "selftest"
    wav = td / "wb_sample.wav"
    make_test_audio(wav)
    profile = build_profile("工作台自测", wav, mode="deep", save=False)
    req = ComposeRequest(singer="工作台自测", title="部件测试", style="pop", seed=5)
    melody = generate_melody(profile, req)
    arrangement = build_arrangement(profile, melody, "pop")
    state = {
        "singer": "工作台自测", "title": "部件测试", "mood": "温柔", "style": "pop",
        "lang": "zh", "mode": "fresh", "seed": 5, "melody": melody, "arrangement": arrangement, "lyrics": "",
    }

    r = regenerate_part(profile, state, "lyrics", {"mood": "温柔", "seed": 3})
    assert r["ok"] and r["budget"]["ok"], r["budget"]["issues"]
    state = r["state"]
    print("[1] 重新作词预算:", r["budget"]["ok"], "|", r["lyrics"].splitlines()[1])

    r = regenerate_part(profile, state, "melody", {"seed": 11})
    state = r["state"]
    assert r["ok"] and r["melody"]["notes"]
    print("[2] 重新作曲:", r["melody"]["key"], r["melody"]["bpm"], "BPM | 下游提示:", r["message"])

    r = regenerate_part(profile, state, "lyrics", {"mood": "夜晚", "seed": 7})
    state = r["state"]
    assert r["budget"]["ok"], r["budget"]["issues"]
    print("[3] 换情绪再作词:", r["budget"]["ok"])

    r = regenerate_part(profile, state, "arrangement", {"style": "anime"})
    state = r["state"]
    assert r["arrangement"]["style"] == "anime"
    print("[4] 重新编曲:", r["arrangement"]["style_label"])

    r = regenerate_part(profile, state, "vocals", {"seed": 9})
    assert r["ok"] and r["workflow"]["2"]["class_type"] == "YuE2GenerateMusic"
    assert r["workflow"]["2"]["inputs"]["abc"] == ""
    print("[5] 重新生成演唱工作流（全新）: 节点", len(r["workflow"]))

    # ABC 往返解析
    parsed = parse_abc(melody["abc"], title="部件测试")
    assert len(parsed["notes"]) == len(melody["notes"]), (len(parsed["notes"]), len(melody["notes"]))
    print("[6] ABC 解析往返: 音符", len(parsed["notes"]), "调性", parsed["key"], "BPM", parsed["bpm"])

    # 原伴奏模式：用原曲 ABC 作为旋律参考
    ref_melody = parsed
    state["mode"] = "original"
    state["reference"] = {"abc": melody["abc"], "melody": ref_melody}
    r = regenerate_part(profile, state, "lyrics", {"mood": "温柔", "seed": 2})
    assert r["budget"]["ok"], r["budget"]["issues"]
    state = r["state"]
    r = regenerate_part(profile, state, "vocals", {"seed": 2})
    assert r["workflow"]["2"]["inputs"]["abc"], "原伴奏模式应带 ABC"
    assert any("原伴奏" in w for w in r["warnings"])
    print("[7] 原伴奏模式: 按原曲预算", True, "| 警告", len(r["warnings"]), "条")
    print("ALL WORKBENCH PASS")


if __name__ == "__main__":
    main()
