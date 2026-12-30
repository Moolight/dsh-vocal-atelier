"""端到端模块验证：采样档案 → 作曲 → 编曲 → 作词对账 → Comfy 工作流 → 克隆方案。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.analysis.session import build_profile  # noqa: E402
from backend.clone.voice_clone import list_providers, prepare_clone  # noqa: E402
from backend.creation.arranger import build_arrangement  # noqa: E402
from backend.creation.comfy_bridge import build_yue2_workflow, describe_capabilities  # noqa: E402
from backend.creation.composer import ComposeRequest, export_midi, generate_melody  # noqa: E402
from backend.creation.lyricist import build_lyric_skeleton, check_lyrics_budget  # noqa: E402
from backend.io.profile_store import load_profile  # noqa: E402
from tests.test_comfort import make_test_audio  # noqa: E402


def main() -> None:
    td = ROOT / "drafts" / "selftest"
    td.mkdir(parents=True, exist_ok=True)
    wav = td / "e2e_sample.wav"
    make_test_audio(wav)

    singer = "自测歌手"
    profile = build_profile(singer, wav, mode="deep", save=True)
    assert profile["analysis"]["ok"]
    assert load_profile(singer) is not None
    print("[1] 档案已保存:", profile["analysis"]["comfortable_range"])

    req = ComposeRequest(singer=singer, title="自测之歌", style="anime", range_mode="comfort", seed=7)
    melody = generate_melody(profile, req)
    assert melody["constraints"]["ok"], melody["constraints"]
    lo, hi = melody["range"]
    assert all(lo <= n["midi"] <= hi for n in melody["notes"])
    midi_path = export_midi(melody, td / "e2e_melody.mid")
    assert midi_path.read_bytes().startswith(b"MThd")
    print("[2] 旋律合规:", melody["key"], melody["bpm"], "BPM,", len(melody["notes"]), "音符 ->", midi_path.name)

    arrangement = build_arrangement(profile, melody, "anime", external_tracks=[str(wav)])
    assert len(arrangement["chord_progression"]) == 8
    assert any(t["source"] == "external" for t in arrangement["tracks"])
    print("[3] 编曲:", arrangement["style_label"], "|", "/".join(arrangement["chord_progression"]))

    skeleton = build_lyric_skeleton(melody, "海与灯")
    assert "[Chorus]" in skeleton["text"]
    bad = "[Verse]\n" + "\n".join("这是一句故意塞得特别特别长的中文歌词用来测试音节超载检测" for _ in range(30)) + "\n"
    res = check_lyrics_budget(bad, melody)
    assert not res["ok"] and any("超载" in i for i in res["issues"])
    print("[4] 作词对账拦住超载:", res["issues"][0])

    wf = build_yue2_workflow(arrangement["style_prompt"], skeleton["text"], duration=melody["estimated_sec"], title=req.title)
    assert wf["2"]["class_type"] == "YuE2GenerateMusic"
    (td / "e2e_yue2_api.json").write_text(json.dumps(wf, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[5] YuE2 工作流节点数:", len(wf))

    providers = list_providers()
    assert any(p["id"] == "reference_guided" for p in providers)
    plan = prepare_clone(profile, "breeze_clone", allow_partner=False)
    assert not plan["ok"] and "默认关闭" in plan["reason"]
    plan2 = prepare_clone(profile, "reference_guided")
    assert plan2["ok"] and "Vocal range" in plan2["voice_prompt"]
    print("[6] 克隆后端数:", len(providers), "| 云端默认关闭已验证")

    caps = describe_capabilities()
    print("[7] Comfy 在线:", caps["comfy"]["online"], "| 本地可用:",
          [c["label"] for c in caps.get("capabilities", []) if c["ready"] and c["mode"] == "local"])
    print("ALL E2E PASS")


if __name__ == "__main__":
    main()
