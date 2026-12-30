"""导出能力验证：多轨 MIDI / MusicXML / LRC·SRT / RPP / 音频转码 / ZIP 工程包。"""
from __future__ import annotations

import struct
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.analysis.session import build_profile  # noqa: E402
from backend.clone.voice_clone import build_local_clone_workflow  # noqa: E402
from backend.creation.arranger import build_arrangement  # noqa: E402
from backend.creation.composer import ComposeRequest, generate_melody  # noqa: E402
from backend.io.exporters import (  # noqa: E402
    export_bundle,
    export_midi_multitrack,
    export_musicxml,
    export_profile_csv,
    export_reaper_project,
    lrc_to_srt,
    transcode_audio,
)
from tests.test_comfort import make_test_audio  # noqa: E402


def main() -> None:
    td = ROOT / "drafts" / "selftest"
    td.mkdir(parents=True, exist_ok=True)
    wav = td / "export_sample.wav"
    make_test_audio(wav)

    profile = build_profile("导出自测", wav, mode="deep", save=False)
    melody = generate_melody(profile, ComposeRequest(singer="导出自测", title="导出测试曲", seed=11))
    arrangement = build_arrangement(profile, melody, "pop")

    mid = export_midi_multitrack(melody, arrangement, td / "out_multitrack.mid")
    data = mid.read_bytes()
    assert data[:4] == b"MThd"
    fmt, ntracks, tpq = struct.unpack(">HHH", data[8:14])
    assert fmt == 1 and ntracks == 5 and tpq == 480, (fmt, ntracks, tpq)
    print("[1] 多轨 MIDI: format", fmt, "tracks", ntracks, "size", len(data))

    xmlp = export_musicxml(melody, td / "out.musicxml")
    tree = ET.parse(xmlp)
    root = tree.getroot()
    assert root.tag == "score-partwise"
    measures = root.findall("./part/measure")
    assert len(measures) >= 30
    print("[2] MusicXML: measures", len(measures), "notes", len(root.findall(".//note")))

    lrc = "[00:12.00]灯亮起来\n[00:16.50]我把名字唱出来\n"
    srt = lrc_to_srt(lrc)
    assert "00:00:12,000 -->" in srt and "00:00:16,500 -->" in srt
    print("[3] LRC -> SRT: 2 条字幕")

    csvp = export_profile_csv(profile, td / "profile.csv")
    assert csvp.read_bytes().startswith(b"\xef\xbb\xbf")
    rpp = export_reaper_project("导出测试曲", melody["bpm"], [{"name": "Vocal", "file": "a.wav"}], td / "out.rpp")
    assert "TEMPO" in rpp.read_text(encoding="utf-8") and "<SOURCE WAVE" in rpp.read_text(encoding="utf-8")
    print("[4] 档案 CSV + Reaper RPP OK")

    for fmt in ("wav", "wav24", "flac", "mp3", "ogg", "m4a"):
        out = transcode_audio(wav, td / ("transcoded." + fmt), fmt)
        assert out.stat().st_size > 1000, fmt
    print("[5] 音频转码 6 种格式全通")

    bundle = export_bundle(
        "导出自测", "导出测试曲", melody, arrangement,
        lyrics="[Verse]\n灯亮起来，我把名字唱出来", profile=profile,
        audio_path=wav, audio_formats=["wav", "mp3"],
    )
    with zipfile.ZipFile(bundle["zip"]) as zf:
        names = zf.namelist()
        assert all(any(k in n for n in names) for k in (
            "_multitrack.mid", ".musicxml", ".abc", ".lrc", ".srt", ".rpp", "_profile.csv", ".wav", ".mp3", "README"
        ))
        assert not any(n.startswith("/") or ".." in n for n in names)
    print("[6] 工程包 ZIP:", len(names), "个文件 ->", bundle["zip"])

    wf = build_local_clone_workflow("灯火落在海面上", ref_audio_name="ref.wav", ref_text="测试参考句", speaker="婷婷哼唱")
    assert wf["1"]["class_type"] == "SparkTTSClone"
    assert wf["1"]["inputs"]["custom_clone_audio"] == ["3", 0]
    assert wf["3"]["class_type"] == "LoadAudio"
    print("[7] 本地 Spark-TTS 克隆工作流:", list(wf.keys()))
    print("ALL EXPORT PASS")


if __name__ == "__main__":
    main()
