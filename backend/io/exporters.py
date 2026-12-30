"""主流应用可导入的工程导出：多轨 MIDI、MusicXML、LRC/SRT、Reaper RPP、音频转码、ZIP 工程包。"""
from __future__ import annotations

import csv
import html
import io
import json
import re
import struct
import subprocess
import shutil
import zipfile
from pathlib import Path

from ..analysis.comfort import NOTE_NAMES
from ..config import CONTENT, FFMPEG, ROOT
from .profile_store import safe_name

EXPORT_DIR = ROOT / "drafts" / "exports"
AUDIO_FORMATS = {
    "wav": ("wav", ["-c:a", "pcm_s16le"]),
    "wav24": ("wav", ["-c:a", "pcm_s24le"]),
    "flac": ("flac", ["-c:a", "flac", "-compression_level", "5"]),
    "mp3": ("mp3", ["-c:a", "libmp3lame", "-q:a", "2"]),
    "ogg": ("ogg", ["-c:a", "libopus", "-b:a", "128k"]),
    "m4a": ("m4a", ["-c:a", "aac", "-b:a", "192k"]),
}
SRT_TIME_RE = re.compile(r"(\d{1,2}):(\d{2})(?:[.:](\d{1,3}))?")


def _varlen(value: int) -> bytes:
    buf = [value & 0x7F]
    value >>= 7
    while value:
        buf.append((value & 0x7F) | 0x80)
        value >>= 7
    return bytes(reversed(buf))


def _midi_track(events: list[tuple[int, int, bytes]]) -> bytes:
    events.sort(key=lambda e: (e[0], e[1]))
    data = bytearray()
    last = 0
    for tick, _, payload in events:
        data += _varlen(tick - last) + payload
        last = tick
    data += b"\x00\xff\x2f\x00"
    return b"MTrk" + struct.pack(">I", len(data)) + bytes(data)


def _chord_root_and_minor(chord: str) -> tuple[int, bool]:
    clean = chord.replace("^", "")
    m = re.match(r"([A-G]#?)(m?)", clean)
    if not m:
        return 0, False
    return NOTE_NAMES.index(m.group(1)), m.group(2) == "m"


def export_midi_multitrack(melody: dict, arrangement: dict, path: str | Path) -> Path:
    """标准 MIDI Type 1：人声 / 和弦 / 贝斯 / 鼓，可直接拖进主流 DAW。"""
    tpq = 480
    bpm = int(melody["bpm"])
    tempo = int(round(60_000_000 / bpm))
    chords = arrangement.get("chord_progression") or []
    style = arrangement.get("style", "pop")

    # Track 0: 全局信息
    meta = [
        (0, 0, b"\xff\x03\x0bVocal Atelier"),
        (0, 0, b"\xff\x51\x03" + tempo.to_bytes(3, "big")),
        (0, 0, b"\xff\x58\x04\x04\x02\x18\x08"),
    ]
    tracks = [_midi_track(meta)]

    # Track 1: 人声旋律（GM 54 Voice Oohs）
    vocal = [(0, 0, b"\xff\x03\x0bLead Vocal"), (0, 0, b"\xc0\x36")]
    for n in melody["notes"]:
        on = int(round(n["start_beat"] * tpq))
        off = int(round((n["start_beat"] + n["dur"]) * tpq))
        vocal.append((on, 2, bytes([0x90, n["midi"], 92])))
        vocal.append((off, 1, bytes([0x80, n["midi"], 0])))
    tracks.append(_midi_track(vocal))

    # Track 2: 和弦（GM 0 钢琴）
    keys = [(0, 0, b"\xff\x03\x06Chords"), (0, 0, b"\xc1\x00")]
    # Track 3: 贝斯（GM 32 原声贝斯）
    bass = [(0, 0, b"\xff\x03\x04Bass"), (0, 0, b"\xc2\x20")]
    # Track 4: 鼓（GM 打击乐通道 9）
    drums = [(0, 0, b"\xff\x03\x05Drums")]
    sparse = style in ("ballad", "ambient", "folk")
    for bar_i, chord in enumerate(chords):
        base_beat = bar_i * 4
        root_pc, minor = _chord_root_and_minor(chord)
        # 和弦在中央 C 附近展开
        chord_notes = [60 + root_pc, 60 + root_pc + (3 if minor else 4), 60 + root_pc + 7]
        for midi in chord_notes:
            on = int(base_beat * tpq)
            off = int((base_beat + 3.8) * tpq)
            keys.append((on, 2, bytes([0x91, midi, 68])))
            keys.append((off, 1, bytes([0x81, midi, 0])))
        # 贝斯根音
        bnote = 36 + root_pc
        for beat_off, dur in ((0, 1.8), (2, 1.8)):
            on = int((base_beat + beat_off) * tpq)
            off = int((base_beat + beat_off + dur) * tpq)
            bass.append((on, 2, bytes([0x92, bnote, 80])))
            bass.append((off, 1, bytes([0x82, bnote, 0])))
        # 鼓型
        if style not in ("ambient",):
            for kick_b in (0, 2):
                t = int((base_beat + kick_b) * tpq)
                drums.append((t, 2, b"\x99\x24\x78"))
                drums.append((t + 60, 1, b"\x89\x24\x00"))
            if not sparse:
                for snare_b in (1, 3):
                    t = int((base_beat + snare_b) * tpq)
                    drums.append((t, 2, b"\x99\x26\x70"))
                    drums.append((t + 60, 1, b"\x89\x26\x00"))
            for hat_i in range(8 if not sparse else 4):
                t = int((base_beat + hat_i * (0.5 if not sparse else 1.0)) * tpq)
                drums.append((t, 2, b"\x99\x2a\x4c"))
                drums.append((t + 40, 1, b"\x89\x2a\x00"))
    tracks.extend([_midi_track(keys), _midi_track(bass), _midi_track(drums)])

    header = b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), tpq)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + b"".join(tracks))
    return path


def export_musicxml(melody: dict, path: str | Path) -> Path:
    """MusicXML 3.1 partwise，MuseScore / Sibelius / Finale / Dorico 可直接打开。"""
    step_alter = {n: (n[0], 1 if "#" in n else 0) for n in NOTE_NAMES}
    key_str = melody.get("key", "C 大调")
    root_pc, mode = 0, "major"
    for pc, name in enumerate(NOTE_NAMES):
        if key_str.startswith(name):
            root_pc, mode = pc, ("minor" if "小调" in key_str else "major")
            break
    fifths = {0: 0, 7: 1, 2: 2, 9: 3, 4: 4, 11: 5, 6: 6, 1: -1, 8: -2, 3: -3, 10: -4, 5: -5}.get(root_pc, 0)
    if mode == "minor":
        fifths -= 3
    bpm = int(melody["bpm"])
    dur_type = {1.0: "quarter", 0.5: "eighth", 2.0: "half", 4.0: "whole"}
    divisions = 2

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 3.1 Partwise//EN" "http://www.musicxml.org/dtds/partwise.dtd">',
        '<score-partwise version="3.1">',
        f"  <work><work-title>{html.escape(melody['title'])}</work-title></work>",
        f"  <identification><creator type=\"composer\">Vocal Atelier / {html.escape(melody['singer'])}</creator></identification>",
        '  <part-list><score-part id="P1"><part-name>Lead Vocal</part-name></score-part></part-list>',
        '  <part id="P1">',
    ]
    # 按每小节 4 拍切分音符
    bars: dict[int, list[dict]] = {}
    for n in melody["notes"]:
        bar = int(n["start_beat"] // 4)
        bars.setdefault(bar, []).append(n)
    total_bars = max(bars.keys(), default=0) + 1
    for bar in range(total_bars):
        lines.append(f'    <measure number="{bar + 1}">')
        if bar == 0:
            lines += [
                f"      <attributes><divisions>{divisions}</divisions>",
                f"        <key><fifths>{fifths}</fifths></key>",
                "        <time><beats>4</beats><beat-type>4</beat-type></time>",
                "        <clef><sign>G</sign><line>2</line></clef>",
                "      </attributes>",
                f'      <direction placement="above"><direction-type><metronome><beat-unit>quarter</beat-unit>'
                f'<per-minute>{bpm}</per-minute></metronome></direction-type><sound tempo="{bpm}"/></direction>',
            ]
        cur = float(bar * 4)
        for n in sorted(bars.get(bar, []), key=lambda x: x["start_beat"]):
            gap = n["start_beat"] - cur
            if gap > 0.01:
                lines.append(
                    f'      <note><rest/><duration>{int(round(gap * divisions))}</duration>'
                    f'<type>{dur_type.get(gap, "quarter")}</type></note>'
                )
            midi = n["midi"]
            step, alter = step_alter[NOTE_NAMES[midi % 12]]
            octave = midi // 12 - 1
            dur = int(round(n["dur"] * divisions))
            lines.append(
                f"      <note><pitch><step>{step}</step>"
                + (f"<alter>{alter}</alter>" if alter else "")
                + f"<octave>{octave}</octave></pitch>"
                + f"<duration>{dur}</duration><type>{dur_type.get(n['dur'], 'quarter')}</type></note>"
            )
            cur = n["start_beat"] + n["dur"]
        if cur < bar * 4 + 4 - 0.01:
            gap = bar * 4 + 4 - cur
            lines.append(
                f'      <note><rest/><duration>{int(round(gap * divisions))}</duration>'
                f'<type>{dur_type.get(gap, "whole")}</type></note>'
            )
        lines.append("    </measure>")
    lines += ["  </part>", "</score-partwise>"]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _fmt_lrc_time(sec: float) -> str:
    m = int(sec // 60)
    s = sec - m * 60
    return f"[{m:02d}:{s:05.2f}]"


def _fmt_srt_time(sec: float) -> str:
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h:02d}:{m:02d}:{int(s):02d},{int(round((s - int(s)) * 1000)):03d}"


def lrc_to_srt(lrc_text: str) -> str:
    """把标准 LRC 转成 SRT 字幕（剪映 / Premiere / 字幕播放器通用）。"""
    items: list[tuple[float, str]] = []
    for line in lrc_text.splitlines():
        m = re.match(r"\s*\[(\d{1,2}):(\d{2})(?:[.:](\d{1,3}))?\]\s*(.*)", line)
        if not m:
            continue
        sec = int(m.group(1)) * 60 + int(m.group(2))
        frac = m.group(3) or "0"
        sec += float(frac) / (100 if len(frac) == 2 else (10 if len(frac) == 1 else 1000))
        text = m.group(4).strip()
        if text:
            items.append((sec, text))
    items.sort(key=lambda x: x[0])
    out = []
    for i, (sec, text) in enumerate(items):
        end = items[i + 1][0] if i + 1 < len(items) else sec + 3.0
        out.append(f"{i + 1}\n{_fmt_srt_time(sec)} --> {_fmt_srt_time(max(end, sec + 0.5))}\n{text}\n")
    return "\n".join(out)


def estimated_lrc(lyrics: str, melody: dict) -> str:
    """从歌词与旋律结构生成估算时间轴；正式成品请用 SongLRC / Whisper 对齐覆盖。"""
    from ..creation.lyricist import parse_lyrics_sections

    bpm = melody["bpm"]
    out = [f"# 估算时间轴（{bpm} BPM，按每 4 拍一行）；正式成品请用歌词对齐覆盖"]
    sec = (4 * 4) * 60 / bpm  # 跳过 4 小节前奏
    for block in parse_lyrics_sections(lyrics):
        if block["tag"] == "Intro":
            continue
        for line in block["lines"]:
            if line.strip().startswith("（") or line.strip().startswith("#"):
                continue
            out.append(_fmt_lrc_time(sec) + line)
            sec += 4 * 60 / bpm
        sec += 0.5
    return "\n".join(out) + "\n"


def export_profile_csv(profile: dict, path: str | Path) -> Path:
    """声域档案导出成 Excel 可直接打开的 CSV（带 BOM）。"""
    a = profile.get("analysis", {})
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["歌手", profile.get("singer"), "采样模式", profile.get("mode")])
    w.writerow(["舒适音区", a.get("comfortable_range"), "可用音区", a.get("usable_range")])
    w.writerow(["换声点", (a.get("passaggio") or {}).get("name", ""), "推荐调性",
                "/".join(k["key"] for k in a.get("recommended_keys", [])[:3])])
    w.writerow([])
    w.writerow(["音名", "MIDI", "频率Hz", "占比", "音准偏差cent", "置信度", "稳定度", "舒适分", "判定"])
    for info in (a.get("per_note") or {}).values():
        w.writerow([info["name"], info["midi"], info["hz"], info["share"], info["cents_std"],
                    info["confidence"], info["stability"], info["comfort"], info["label"]])
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\ufeff" + buf.getvalue(), encoding="utf-8")
    return path


def export_reaper_project(
    title: str,
    bpm: int,
    tracks: list[dict],
    path: str | Path,
) -> Path:
    """生成 Reaper .RPP 工程文件，可直接打开多轨引用。"""
    lines = [
        '<REAPER_PROJECT 0.1 "7.0" 0',
        f"  TEMPO {bpm} 4 4",
        '  RIPPLE 0',
    ]
    for i, t in enumerate(tracks):
        src = t.get("file", "")
        ext = Path(src).suffix.lower()
        kind = "WAVE" if ext in (".wav", ".flac", ".mp3", ".m4a", ".ogg") else "MIDI"
        lines += [
            f"  <TRACK {{ {i+1} }}",
            f"    NAME {t['name']}",
            "    <ITEM",
            "      POSITION 0",
            f"      LENGTH {t.get('length', 240)}",
            f"      <SOURCE {kind}",
            f'        FILE "{src}"',
            "      >",
            "    >",
            "  >",
        ]
    lines.append(">")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def transcode_audio(src: str | Path, dst: str | Path, fmt: str = "wav") -> Path:
    """用本机 ffmpeg 转码成 DAW/播放器通用格式。"""
    if fmt not in AUDIO_FORMATS:
        raise ValueError(f"不支持的音频格式：{fmt}")
    src, dst = Path(src), Path(dst)
    if not src.is_file():
        raise FileNotFoundError(src)
    if not (Path(FFMPEG).is_file() or shutil.which(FFMPEG)):
        raise RuntimeError(f"未找到 ffmpeg：{FFMPEG}")
    ext, codec_args = AUDIO_FORMATS[fmt]
    if dst.suffix.lower() != "." + ext:
        dst = dst.with_suffix("." + ext)
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [FFMPEG, "-y", "-v", "error", "-i", str(src), *codec_args, str(dst)],
        check=True,
    )
    return dst


def export_bundle(
    singer: str,
    title: str,
    melody: dict,
    arrangement: dict,
    lyrics: str = "",
    profile: dict | None = None,
    audio_path: str | Path | None = None,
    audio_formats: list[str] | None = None,
) -> dict:
    """导出一整套主流软件可用的工程包（目录 + ZIP）。"""
    base = safe_name(singer) + "-" + safe_name(title)
    stage = EXPORT_DIR / base
    stage.mkdir(parents=True, exist_ok=True)
    for sub in ("01_Audio", "02_MIDI", "03_Score", "04_Lyrics", "05_DAW", "06_Profile"):
        (stage / sub).mkdir(parents=True, exist_ok=True)

    files: list[Path] = []
    files.append(export_midi_multitrack(melody, arrangement, stage / "02_MIDI" / f"{base}_multitrack.mid"))
    files.append(export_musicxml(melody, stage / "03_Score" / f"{base}.musicxml"))
    (stage / "03_Score" / f"{base}.abc").write_text(melody["abc"], encoding="utf-8")

    lrc = estimated_lrc(lyrics or "", melody)
    (stage / "04_Lyrics" / f"{base}.lrc").write_text(lrc, encoding="utf-8")
    (stage / "04_Lyrics" / f"{base}.srt").write_text(lrc_to_srt(lrc), encoding="utf-8")
    (stage / "04_Lyrics" / f"{base}.txt").write_text(lyrics or "", encoding="utf-8")

    if profile:
        files.append(export_profile_csv(profile, stage / "06_Profile" / f"{safe_name(singer)}_profile.csv"))
        (stage / "06_Profile" / f"{safe_name(singer)}_profile.json").write_text(
            json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    audio_tracks = []
    if audio_path and Path(audio_path).is_file():
        for fmt in (audio_formats or ["wav", "flac", "mp3"]):
            try:
                out = transcode_audio(audio_path, stage / "01_Audio" / f"{base}.{fmt}", fmt)
                files.append(out)
                if fmt == "wav":
                    audio_tracks.append({"name": "Rendered Vocal", "file": f"01_Audio/{out.name}", "length": melody["estimated_sec"]})
            except Exception:  # noqa: BLE001
                continue

    midi_rel = f"02_MIDI/{base}_multitrack.mid"
    rpp_tracks = [
        {"name": "Lead Vocal (MIDI)", "file": midi_rel, "length": melody["estimated_sec"]},
        {"name": "Chords & Bass (MIDI)", "file": midi_rel, "length": melody["estimated_sec"]},
    ] + audio_tracks
    files.append(export_reaper_project(title, melody["bpm"], rpp_tracks, stage / "05_DAW" / f"{base}.rpp"))

    guide = (
        f"《{title}》工程包导入说明\n"
        "========================\n"
        "01_Audio/  : WAV / FLAC / MP3，拖进任何 DAW（Ableton Live、FL Studio、Logic Pro、Cubase、Reaper、GarageBand）即可。\n"
        "02_MIDI/   : 多轨 Type 1 MIDI（人声/和弦/贝斯/鼓），拖进 DAW 后可自由换音色、改调、分轨编辑。\n"
        "03_Score/  : MusicXML 供 MuseScore / Sibelius / Finale / Dorico 打开；ABC 供乐谱工具与 YuE2 使用。\n"
        "04_Lyrics/ : LRC 供音乐播放器与卡拉 OK；SRT 供剪映 / Premiere / 视频字幕；TXT 为纯歌词。\n"
        "05_DAW/    : .RPP 可直接用 Reaper 打开多轨工程。\n"
        "06_Profile/: 声域档案 JSON + CSV（Excel 可开），记录舒适区与每个半音的稳定度。\n\n"
        "注意：04_Lyrics 的时间轴是按 BPM 估算的；用 ComfyUI 生成成品后，"
        "可再用 SongLRC / Whisper 对齐替换成实测时间轴。\n"
    )
    (stage / "README_导入说明.txt").write_text(guide, encoding="utf-8")

    zip_path = CONTENT / "songs" / f"{base}_工程包.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(stage.rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(stage))
    return {
        "stage": str(stage),
        "zip": str(zip_path),
        "files": [str(p.relative_to(stage)).replace("\\", "/") for p in sorted(stage.rglob("*")) if p.is_file()],
    }
