"""声域工坊本地 Web 服务：标准库实现，零新增依赖。"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import shutil
import socket
import subprocess
import sys
import threading
import urllib.parse
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.analysis.session import build_profile, get_protocol  # noqa: E402
from backend.analysis.chart_data import get_chart_data  # noqa: E402
from backend.analysis import realtime as realtime_service  # noqa: E402
from backend.agent_config import DEFAULT_AGENTS, load_agent_config, save_agent_config  # noqa: E402
from backend.setup import check_environment, install_component, offline_capability  # noqa: E402
from backend import llm as llm_service  # noqa: E402
from backend.analysis.lyric_align import (  # noqa: E402
    align_lrc as whisper_align_lrc,
    build_songlrc_workflow,
    check_install as lyric_install_status,
    transcribe as whisper_transcribe,
)
from backend.clone.voice_clone import (  # noqa: E402
    build_local_clone_workflow,
    list_providers,
    prepare_clone,
)
from backend.config import CONTENT, FFMPEG, HOST, PORT, SETTINGS_DIR, ensure_dirs  # noqa: E402
from backend.config import env_info  # noqa: E402
from backend.creation.arranger import build_arrangement, load_presets  # noqa: E402
from backend.creation.comfy_bridge import (  # noqa: E402
    build_yue2_workflow,
    describe_capabilities,
    probe,
    submit,
    upload_audio,
)
from backend.creation.composer import ComposeRequest, export_midi, generate_melody  # noqa: E402
from backend.creation.coaching import build_coaching_plan  # noqa: E402
from backend.creation.variants import build_variants  # noqa: E402
from backend.creation.workbench import PARTS, load_workbench, regenerate_part, save_workbench  # noqa: E402
from backend.creation.abc_tools import analyze_reference_audio, parse_abc  # noqa: E402
from backend.creation.lyricist import build_lyric_skeleton, check_lyrics_budget  # noqa: E402
from backend.creation.lyrics_gen import generate_lyrics  # noqa: E402
from backend.io.profile_store import (  # noqa: E402
    list_profiles,
    load_profile,
    safe_name,
    save_song_text,
)
from backend.io.exporters import export_bundle, transcode_audio  # noqa: E402
from backend.io.library import list_assets, load_asset  # noqa: E402
from backend.lazy import one_click_compose, today_plan  # noqa: E402
from backend.training.coach import evaluate_attempt, training_status  # noqa: E402
from backend.training.curriculum import get_lesson  # noqa: E402
from backend.training.demo import DEMO_SPECS, synthesize_demo  # noqa: E402

UPLOAD_DIR = ROOT / "drafts" / "uploads"
ALIGN_DIR = ROOT / "drafts" / "align"
MEDIUM_MODEL = ROOT / ".cache" / "faster-whisper-medium"
FRONTEND_DIR = ROOT / "frontend"


def _save_upload(filename: str, b64: str) -> Path:
    ensure_dirs()
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    raw = base64.b64decode(b64.split(",", 1)[-1])
    if len(raw) > 40 * 1024 * 1024:
        raise ValueError("音频超过 40 MB，请压缩或截取后重试")
    ext = Path(filename or "recording.webm").suffix.lower() or ".webm"
    src = UPLOAD_DIR / f"upload_{safe_name('src' + ext)}"
    src.write_bytes(raw)
    if ext == ".wav":
        return src
    if not (Path(FFMPEG).is_file() or shutil.which(FFMPEG)):
        raise RuntimeError("未找到 ffmpeg，无法转码该音频格式")
    dst = UPLOAD_DIR / (src.stem + ".wav")
    subprocess.run(
        [FFMPEG, "-y", "-v", "error", "-i", str(src), "-ac", "1", "-ar", "22050", str(dst)],
        check=True,
    )
    return dst


class Handler(BaseHTTPRequestHandler):
    server_version = "VocalAtelier/0.1"

    def log_message(self, fmt: str, *args: object) -> None:
        print(f"[VA] {self.address_string()} {fmt % args}")

    def _send(self, obj: object, code: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path) -> None:
        if not path.is_file():
            self._send({"error": "not found"}, 404)
            return
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text") or ctype == "application/javascript" else ""))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json_body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length == 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        route = parsed.path
        try:
            if route == "/api/health":
                self._send({"ok": True, "env": env_info(), "comfy": probe(), "profiles": list_profiles()})
            elif route == "/api/env/info":
                self._send(env_info())
            elif route == "/api/lan/status":
                self._send(lan_status())
            elif route == "/api/llm/status":
                self._send(llm_service.status())
            elif route == "/api/llm/balance":
                self._send(llm_service.fetch_balance())
            elif route == "/api/setup/status":
                self._send(check_environment())
            elif route == "/api/offline/capability":
                self._send(offline_capability())
            elif route == "/api/training/status":
                self._send(training_status())
            elif route == "/api/training/demo":
                lid = qs.get("lesson_id", ["l0_hum"])[0]
                if lid not in DEMO_SPECS:
                    self._send({"error": "未知课程"}, 404)
                    return
                slow = qs.get("slow", ["0"])[0] in ("1", "true", "yes")
                voice = qs.get("voice", ["female"])[0]
                wav_bytes, label, ms = synthesize_demo(lid, slow=slow, voice=voice)
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(wav_bytes)))
                self.send_header("X-Demo-Label", urllib.parse.quote(label))
                self.send_header("X-Demo-Ms", str(ms))
                self.send_header("X-Demo-Voice", voice)
                self.send_header("Cache-Control", "public, max-age=86400")
                self.end_headers()
                self.wfile.write(wav_bytes)
            elif route == "/api/lazy/today":
                self._send(today_plan())
            elif route == "/api/creation/workbench":
                singer = qs.get("singer", ["默认歌手"])[0]
                title = qs.get("title", ["未命名作品"])[0]
                self._send({"state": load_workbench(singer, title), "parts": PARTS})
            elif route == "/api/agent/config":
                self._send({"config": load_agent_config(), "defaults": DEFAULT_AGENTS})
            elif route == "/api/library":
                self._send(list_assets())
            elif route == "/api/chart/data":
                singer = qs.get("singer", [""])[0]
                if not singer:
                    self._send({"error": "缺少 singer"}, 400)
                    return
                self._send(get_chart_data(singer,
                                          start=float(qs.get("start", ["0"])[0]),
                                          span=float(qs.get("span", ["30"])[0])))
            elif route == "/api/realtime/status":
                self._send(realtime_service.status(qs.get("sid", [""])[0]))
            elif route == "/api/library/load":
                kind = qs.get("kind", ["profile"])[0]
                name = qs.get("name", [""])[0]
                self._send(load_asset(kind, name))
            elif route == "/api/protocol":
                self._send(get_protocol(qs.get("mode", ["simple"])[0]))
            elif route == "/api/profiles":
                self._send({"profiles": list_profiles()})
            elif route == "/api/profile":
                name = qs.get("singer", [""])[0]
                self._send({"profile": load_profile(name)})
            elif route == "/api/presets":
                self._send({"presets": load_presets()})
            elif route == "/api/comfy/capabilities":
                self._send(describe_capabilities())
            elif route == "/api/clone/providers":
                self._send({"providers": list_providers()})
            elif route == "/api/lyric/status":
                st = lyric_install_status()
                st["whisper"]["medium_local_ready"] = (MEDIUM_MODEL / ".ready").is_file()
                st["whisper"]["medium_local_path"] = str(MEDIUM_MODEL)
                self._send(st)
            elif route == "/api/songs":
                songs = sorted({p.stem.rsplit("-", 1)[-1] for p in (CONTENT / "songs").glob("*.melody.json")})
                self._send({"songs": songs})
            elif route.startswith("/download/"):
                rel = urllib.parse.unquote(route[len("/download/"):])
                target = (ROOT / rel).resolve()
                allowed = (CONTENT.resolve(), (ROOT / "drafts" / "exports").resolve())
                if str(target).startswith(str((ROOT / "drafts" / "dev_data").resolve())):
                    allowed = allowed + ((ROOT / "drafts" / "dev_data").resolve(),)
                if not any(str(target).startswith(str(base)) for base in allowed) or not target.is_file():
                    self._send({"error": "文件不存在或不在允许目录"}, 404)
                else:
                    ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
                    body = target.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Content-Disposition", f'attachment; filename*=UTF-8\'\'{urllib.parse.quote(target.name)}')
                    self.end_headers()
                    self.wfile.write(body)
            elif route.startswith("/api/"):
                self._send({"error": "unknown endpoint"}, 404)
            else:
                rel = route.lstrip("/") or "index.html"
                target = (FRONTEND_DIR / rel).resolve()
                if not str(target).startswith(str(FRONTEND_DIR.resolve())):
                    self._send({"error": "forbidden"}, 403)
                else:
                    self._send_file(target)
        except Exception as exc:  # noqa: BLE001
            self._send({"error": str(exc)}, 500)

    def do_POST(self) -> None:  # noqa: N802
        route = urllib.parse.urlparse(self.path).path
        try:
            body = self._json_body()
            if route == "/api/analyze":
                wav = _save_upload(body.get("filename", "recording.webm"), body.get("audio_b64", ""))
                profile = build_profile(
                    body.get("singer") or "默认歌手",
                    wav,
                    mode=body.get("mode", "simple"),
                    save=body.get("save", True),
                )
                self._send(profile, 200 if profile["analysis"].get("ok") else 422)
            elif route == "/api/compose":
                singer = body.get("singer") or "默认歌手"
                profile = load_profile(singer)
                if not profile:
                    self._send({"error": "请先完成采样分析，再开始创作"}, 400)
                    return
                req = ComposeRequest(
                    singer=singer,
                    title=body.get("title") or "未命名作品",
                    mood=body.get("mood") or "温柔",
                    style=body.get("style") or "pop",
                    bpm=int(body.get("bpm") or 0),
                    key=body.get("key") or "",
                    range_mode=body.get("range_mode") or "comfort",
                    seed=int(body.get("seed") or 42),
                    external_refs=body.get("external_refs") or [],
                )
                melody = generate_melody(profile, req)
                arrangement = build_arrangement(profile, melody, req.style, req.external_refs)
                skeleton = build_lyric_skeleton(melody, body.get("theme") or req.title)
                gen = generate_lyrics(melody, mood=req.mood, lang=body.get("lang") or "zh", seed=req.seed)
                abc_path = save_song_text(singer, req.title, "abc", melody["abc"])
                midi_path = export_midi(melody, CONTENT / "songs" / f"{safe_name(singer)}-{safe_name(req.title)}.mid")
                skel_path = save_song_text(singer, req.title, "lyrics.txt", skeleton["text"])
                base = CONTENT / "songs" / f"{safe_name(singer)}-{safe_name(req.title)}"
                save_song_text(singer, req.title, "melody.json", json.dumps(melody, ensure_ascii=False, indent=2))
                save_song_text(singer, req.title, "arrangement.json", json.dumps(arrangement, ensure_ascii=False, indent=2))
                save_workbench({
                    "singer": singer, "title": req.title, "mood": req.mood, "style": req.style,
                    "lang": "zh", "mode": "fresh", "seed": req.seed, "key": melody["key"],
                    "bpm": melody["bpm"], "melody": melody, "arrangement": arrangement,
                    "lyrics": gen["lyrics"],
                })
                self._send({
                    "melody": melody,
                    "arrangement": arrangement,
                    "lyric_skeleton": skeleton,
                    "lyrics": gen["lyrics"],
                    "budget": gen["budget"],
                    "lyrics_engine": gen["engine_label"],
                    "files": [str(abc_path), str(midi_path), str(skel_path), str(base) + ".melody.json"],
                })
            elif route == "/api/lyrics/check":
                singer = body.get("singer") or "默认歌手"
                title = body.get("title") or "未命名作品"
                melody_path = CONTENT / "songs" / f"{safe_name(singer)}-{safe_name(title)}.abc"
                if not melody_path.is_file():
                    self._send({"error": "找不到对应旋律 ABC，请先生成词曲骨架"}, 400)
                    return
                # 从已存 ABC 与音符表重算预算：音符数由 ABC 小节内容解析
                melody = _melody_from_abc(melody_path.read_text(encoding="utf-8"), body.get("bpm") or 100)
                result = check_lyrics_budget(body.get("lyrics", ""), melody, body.get("lang", "zh"))
                self._send(result)
            elif route == "/api/comfy/build":
                singer = body.get("singer") or "默认歌手"
                title = body.get("title") or "未命名作品"
                arrangement = build_arrangement(load_profile(singer) or {}, {
                    "key": body.get("key", "C 大调"), "bpm": int(body.get("bpm") or 100),
                }, body.get("style", "pop"))
                style = arrangement["style_prompt"] + " " + (body.get("extra_style") or "")
                workflow = build_yue2_workflow(
                    style=style,
                    lyrics=body.get("lyrics", ""),
                    duration=float(body.get("duration") or 240),
                    seed=int(body.get("seed") or 424242),
                    title=title,
                )
                path = save_song_text(singer, title, "yue2_api.json", json.dumps(workflow, ensure_ascii=False, indent=2))
                self._send({"ok": True, "workflow_path": str(path), "workflow": workflow})
            elif route == "/api/comfy/submit":
                if not body.get("confirm"):
                    self._send({"error": "生成会占用本机显存与时间，请显式 confirm=true"}, 400)
                    return
                pid = submit(body["workflow"])
                self._send({"ok": True, "prompt_id": pid, "hint": "可在 ComfyUI 界面查看进度；成品落在 ComfyUI 的 output/audio 目录。"})
            elif route == "/api/clone/prepare":
                singer = body.get("singer") or "默认歌手"
                self._send(prepare_clone(
                    load_profile(singer) or {},
                    provider=body.get("provider", "reference_guided"),
                    ref_audio=body.get("ref_audio"),
                    text=body.get("text", ""),
                    allow_partner=bool(body.get("allow_partner", False)),
                ))
            elif route == "/api/clone/workflow":
                ref_name = None
                if body.get("ref_audio_b64"):
                    wav = _save_upload(body.get("ref_audio_name") or "ref.wav", body["ref_audio_b64"])
                    ref_name = upload_audio(wav)
                wf = build_local_clone_workflow(
                    text=body.get("text") or "灯火落在海面上，我把名字轻轻唱出来。",
                    ref_audio_name=ref_name,
                    ref_text=body.get("ref_text") or "",
                    speaker=body.get("speaker") or "婷婷哼唱",
                )
                self._send({"ok": True, "ref_uploaded": ref_name, "workflow": wf})
            elif route == "/api/clone/run":
                if not body.get("confirm"):
                    self._send({"error": "本地克隆会占用显存，请显式 confirm=true"}, 400)
                    return
                pid = submit(body["workflow"])
                self._send({"ok": True, "prompt_id": pid, "hint": "Spark-TTS 克隆已提交到本机 ComfyUI，成品在 output/audio 目录。"})
            elif route == "/api/export/bundle":
                singer = body.get("singer") or "默认歌手"
                title = body.get("title") or "未命名作品"
                base = CONTENT / "songs" / f"{safe_name(singer)}-{safe_name(title)}"
                mp = base.with_suffix(".melody.json")
                if not mp.is_file():
                    self._send({"error": "找不到该作品的旋律文件，请先生成词曲骨架"}, 400)
                    return
                melody = json.loads(mp.read_text(encoding="utf-8"))
                ap = base.with_suffix(".arrangement.json")
                arrangement = json.loads(ap.read_text(encoding="utf-8")) if ap.is_file() else build_arrangement(
                    load_profile(singer) or {}, melody, body.get("style", "pop")
                )
                lyrics_file = base.with_suffix(".lyrics.txt")
                lyrics = body.get("lyrics") or (lyrics_file.read_text(encoding="utf-8") if lyrics_file.is_file() else "")
                audio = body.get("audio_path")
                res = export_bundle(
                    singer, title, melody, arrangement, lyrics=lyrics,
                    profile=load_profile(singer), audio_path=audio,
                    audio_formats=body.get("audio_formats") or ["wav", "flac", "mp3"],
                )
                res["download_url"] = "/download/" + urllib.parse.quote(str(Path(res["zip"]).relative_to(ROOT)).replace("\\", "/"))
                self._send(res)
            elif route == "/api/export/transcode":
                # 下载路由只放行 content/ 与 drafts/exports/，转码产物统一落在后者
                safe_dst = ROOT / "drafts" / "exports" / "transcodes" / Path(body.get("dst") or "out").name
                out = transcode_audio(body["src"], safe_dst, body.get("fmt", "wav"))
                self._send({"ok": True, "path": str(out),
                            "download_url": "/download/" + urllib.parse.quote(str(out.relative_to(ROOT)).replace("\\", "/"))})
            elif route == "/api/lyric/align":
                audio = Path(body.get("audio_path") or "")
                if not audio.is_file():
                    self._send({"error": "音频文件不存在"}, 400)
                    return
                model_choice = body.get("model", "small")
                model_path = MEDIUM_MODEL if model_choice == "medium" and (MEDIUM_MODEL / ".ready").is_file() else None
                stem = safe_name(audio.stem)
                ALIGN_DIR.mkdir(parents=True, exist_ok=True)
                words_path = ALIGN_DIR / f"{stem}_words.json"
                lyrics_path = ALIGN_DIR / f"{stem}_lyrics.txt"
                lyrics = body.get("lyrics") or ""
                if not lyrics.strip():
                    self._send({"error": "请提供已知歌词（带 [Verse]/[Chorus] 标签）用于单调对齐"}, 400)
                    return
                lyrics_path.write_text(lyrics, encoding="utf-8")
                words = whisper_transcribe(audio, words_path, language=body.get("lang", "zh"), model_path=model_path)
                lrc_path = CONTENT / "songs" / f"{stem}.aligned.lrc"
                whisper_align_lrc(words_path, lyrics_path, audio, lrc_path,
                                  title=body.get("title") or stem, artist=body.get("artist") or "Vocal Atelier")
                self._send({
                    "ok": True,
                    "model": str(model_path) if model_path else "small",
                    "segments": len(words.get("segments") or []),
                    "words": len(words.get("words") or []),
                    "lrc": lrc_path.read_text(encoding="utf-8"),
                    "download_url": "/download/" + urllib.parse.quote(str(lrc_path.relative_to(ROOT)).replace("\\", "/")),
                })
            elif route == "/api/lyric/songlrc-workflow":
                wf = build_songlrc_workflow(
                    lyrics=body.get("lyrics") or "",
                    title=body.get("title") or "Vocal Atelier Song",
                    seconds=float(body.get("seconds") or 240),
                    artist=body.get("artist") or "Vocal Atelier",
                    language=body.get("lang") or "zh",
                )
                self._send({"ok": True, "workflow": wf,
                            "note": "若接在生成工作流后，把 audio 输入连到 SaveAudioAdvanced 的输出，且 filename_prefix 与它逐字一致。"})
            elif route == "/api/coaching/plan":
                singer = body.get("singer") or "默认歌手"
                profile = load_profile(singer)
                if not profile:
                    self._send({"error": "请先完成采样分析"}, 400)
                    return
                plan = build_coaching_plan(profile, save=True)
                rp = Path(plan.get("report_path", ""))
                plan["download_url"] = ("/download/" + urllib.parse.quote(str(rp.relative_to(ROOT)).replace("\\", "/"))
                                        if rp.is_file() else None)
                self._send(plan)
            elif route == "/api/setup/install":
                self._send(install_component(body.get("component", "")))
            elif route == "/api/lan/toggle":
                if body.get("enabled"):
                    self._send(lan_start())
                else:
                    self._send(lan_stop())
            elif route == "/api/llm/config":
                if body.get("clear_key"):
                    llm_service.clear_api_key()
                cfg = llm_service.save_config(body.get("config") or body)
                self._send({"ok": True, "status": llm_service.status()})
            elif route == "/api/llm/download":
                comp = body.get("component") or ""
                self._send({"ok": True, "component": comp, "progress": llm_service.start_download(comp)})
            elif route == "/api/llm/test":
                try:
                    mode = (body.get("mode") or llm_service.load_config().get("mode") or "off")
                    if mode == "off":
                        self._send({"ok": False, "error": "请先选择「本地 Qwen」或「网络 API」并保存"}, 400)
                        return
                    if mode == "api":
                        if body.get("base_url") or body.get("api_key") or body.get("model"):
                            patch = {"mode": "api", "api": {k: body[k] for k in ("base_url", "model", "api_key") if k in body and body[k] != ""}}
                            llm_service.save_config(patch)
                        data = llm_service.chat([{"role": "user", "content": "请只回复：OK"}], max_tokens=8)
                    else:
                        if body.get("model"):
                            llm_service.save_config({"mode": "local", "local": {"model": body["model"]}})
                        llm_service.ensure_local()
                        data = llm_service.chat([{"role": "user", "content": "请只回复：OK"}], max_tokens=8)
                    reply = data.get("choices", [{}])[0].get("message", {}).get("content", "")
                    bal = llm_service.fetch_balance() if mode == "api" else None
                    self._send({"ok": True, "reply": reply, "balance": bal, "status": llm_service.status()})
                except Exception as exc:  # noqa: BLE001
                    self._send({"ok": False, "error": str(exc)}, 400)
            elif route == "/api/realtime/start":
                self._send(realtime_service.start(body.get("singer")))
            elif route == "/api/realtime/feed":
                self._send(realtime_service.feed(body.get("sid") or "", body.get("pcm_b64") or "",
                                                 int(body.get("sr") or 16000)))
            elif route == "/api/realtime/stop":
                self._send(realtime_service.stop(body.get("sid") or ""))
            elif route == "/api/agent/config":
                self._send({"ok": True, "config": save_agent_config(body.get("config") or {})})
            elif route == "/api/training/evaluate":
                lesson = get_lesson(body.get("lesson_id", ""))
                if not lesson:
                    self._send({"error": "找不到该课程"}, 400)
                    return
                rec_dir = CONTENT / "training" / "recordings"
                rec_dir.mkdir(parents=True, exist_ok=True)
                ext = Path(body.get("filename") or "rec.webm").suffix.lower() or ".webm"
                ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                src = rec_dir / f"{lesson['id']}_{ts}{ext}"
                src.write_bytes(base64.b64decode(body.get("audio_b64", "").split(",", 1)[-1]))
                wav = src
                if ext != ".wav":
                    wav = src.with_suffix(".wav")
                    subprocess.run(
                        [FFMPEG, "-y", "-v", "error", "-i", str(src), "-ac", "1", "-ar", "22050", str(wav)],
                        check=True,
                    )
                self._send(evaluate_attempt(lesson, wav, save=True))
            elif route == "/api/lazy/compose":
                self._send(one_click_compose(
                    singer=body.get("singer") or "懒人歌手",
                    mood=body.get("mood") or "温柔",
                    title=body.get("title"),
                ))
            elif route == "/api/creation/reference":
                title = body.get("title") or "原曲"
                if body.get("abc"):
                    melody = parse_abc(body["abc"], title=title)
                    self._send({"ok": True, "abc": body["abc"], "melody": melody})
                    return
                if not body.get("audio_b64"):
                    self._send({"error": "请上传原曲音频，或直接粘贴 ABC 乐谱"}, 400)
                    return
                wav = _save_upload(body.get("filename") or "reference.wav", body["audio_b64"])
                res = analyze_reference_audio(wav, mode=body.get("ref_mode") or "full")
                res["melody"]["title"] = title
                self._send(res)
            elif route == "/api/creation/regenerate":
                singer = body.get("singer") or "默认歌手"
                title = body.get("title") or "未命名作品"
                profile = load_profile(singer)
                if not profile:
                    self._send({"error": "请先完成采样分析或练声"}, 400)
                    return
                state = body.get("state") or load_workbench(singer, title)
                if not state:
                    self._send({"error": "还没有创作状态，请先生成一次或载入作品"}, 400)
                    return
                state.setdefault("singer", singer)
                state.setdefault("title", title)
                res = regenerate_part(profile, state, body.get("part") or "", body.get("options") or {})
                self._send(res)
            elif route == "/api/creation/check":
                state = body.get("state") or {}
                target = (state.get("reference") or {}).get("melody") if state.get("mode") != "fresh" else state.get("melody")
                if not target:
                    target = state.get("melody") or (state.get("reference") or {}).get("melody")
                if not target:
                    self._send({"error": "还没有旋律，无法对账"}, 400)
                    return
                self._send(check_lyrics_budget(body.get("lyrics") or "", target, body.get("lang") or state.get("lang") or "zh"))
            elif route == "/api/variants/compare":
                singer = body.get("singer") or "默认歌手"
                profile = load_profile(singer)
                if not profile:
                    self._send({"error": "请先完成采样分析"}, 400)
                    return
                req = ComposeRequest(
                    singer=singer,
                    title=body.get("title") or "未命名作品",
                    mood=body.get("mood") or "温柔",
                    style=body.get("style") or "pop",
                    bpm=int(body.get("bpm") or 0),
                    key=body.get("key") or "",
                    seed=int(body.get("seed") or 42),
                )
                res = build_variants(profile, req)
                for kind in ("as_is", "optimized"):
                    res[kind]["workflow"] = build_yue2_workflow(
                        style=res[kind]["arrangement"]["style_prompt"],
                        lyrics=body.get("lyrics") or "",
                        duration=res[kind]["melody"]["estimated_sec"],
                        seed=req.seed + (0 if kind == "as_is" else 1),
                        title=req.title + ("-原样" if kind == "as_is" else "-优化"),
                    )
                self._send(res)
            else:
                self._send({"error": "unknown endpoint"}, 404)
        except Exception as exc:  # noqa: BLE001
            self._send({"error": str(exc)}, 500)


# ── 局域网访问（手机/平板同网访问） ─────────────────────────────
LAN_STATE = {"enabled": False, "port": None, "server": None, "thread": None}


def _lan_cfg_path() -> Path:
    ensure_dirs()
    return SETTINGS_DIR / "lan.json"


def _lan_load() -> dict:
    try:
        p = _lan_cfg_path()
        if p.is_file():
            return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        pass
    return {}


def _lan_save(cfg: dict) -> None:
    try:
        _lan_cfg_path().write_text(json.dumps({**_lan_load(), **cfg}, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def _lan_ips() -> list[str]:
    ips: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127.") and not ip.startswith("169.254."):
                ips.add(ip)
    except Exception:  # noqa: BLE001
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.2)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        if not ip.startswith("127."):
            ips.add(ip)
        s.close()
    except Exception:  # noqa: BLE001
        pass
    return sorted(ips)


def lan_status() -> dict:
    cfg = _lan_load()
    port = LAN_STATE["port"] or int(os.environ.get("VA_LAN_PORT") or cfg.get("port") or (PORT + 1))
    ips = _lan_ips()
    urls = [f"http://{ip}:{port}" for ip in ips]
    return {
        "enabled": bool(LAN_STATE["enabled"]),
        "port": port,
        "ips": ips,
        "urls": urls if LAN_STATE["enabled"] else [],
        "potential_urls": urls,
        "hostname": socket.gethostname(),
        "loopback_url": f"http://127.0.0.1:{PORT}",
        "warning": "开启后同一局域网内的设备都能打开本应用（无密码）；请只在可信网络使用，用完建议关掉。若手机打不开，检查 Windows 防火墙是否放行该端口。",
    }


def lan_start() -> dict:
    if LAN_STATE["server"]:
        return lan_status()
    ensure_dirs()
    cfg = _lan_load()
    preferred = int(os.environ.get("VA_LAN_PORT") or cfg.get("port") or (PORT + 1))
    last_err: Exception | None = None
    for port in range(preferred, preferred + 10):
        if port == PORT:
            continue
        try:
            srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
        except OSError as exc:
            last_err = exc
            continue
        srv.daemon_threads = True
        t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.3}, daemon=True)
        t.start()
        LAN_STATE.update({"enabled": True, "port": port, "server": srv, "thread": t})
        _lan_save({"enabled": True, "port": port})
        return lan_status()
    raise RuntimeError(f"局域网端口绑定失败（{preferred}–{preferred + 9}）：{last_err}")


def lan_stop() -> dict:
    srv = LAN_STATE.get("server")
    if srv:
        try:
            srv.shutdown()
            srv.server_close()
        except Exception:  # noqa: BLE001
            pass
    LAN_STATE.update({"enabled": False, "server": None, "thread": None})
    _lan_save({"enabled": False, "port": LAN_STATE.get("port")})
    return lan_status()


def _melody_from_abc(abc: str, bpm: int) -> dict:
    """从 ABC 还原出与 check_lyrics_budget 兼容的简化音符表。"""
    import re

    section = "Verse"
    notes = []
    beat = 0.0
    for line in abc.splitlines():
        line = line.strip()
        if line.startswith("%"):
            section = line.lstrip("% ").strip()
            continue
        if not line or line.startswith(("X:", "T:", "C:", "M:", "L:", "Q:", "K:")):
            continue
        for bar in line.split("|"):
            for tok in bar.split():
                if not tok or tok.startswith("z"):
                    continue
                m = re.match(r"(\^?_?[A-Ga-g,']+)(/2|2)?", tok)
                if not m:
                    continue
                dur = 0.5 if m.group(2) == "/2" else (2.0 if m.group(2) == "2" else 1.0)
                notes.append({"start_beat": beat, "dur": dur, "section": section})
                beat += dur
    return {"notes": notes}


def main() -> None:
    ensure_dirs()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"声域工坊已启动：http://{HOST}:{PORT}")
    print(f"ComfyUI：{probe().get('online')} @ {probe().get('url')}")
    if os.environ.get("VA_LAN") == "1" or _lan_load().get("enabled"):
        try:
            st = lan_start()
            print("局域网访问已恢复：" + " / ".join(st.get("urls") or []))
        except Exception as exc:  # noqa: BLE001
            print("局域网访问启动失败：" + str(exc))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
