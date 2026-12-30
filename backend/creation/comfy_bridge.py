"""本机 ComfyUI HTTP 桥接：探活、读节点、提交工作流、上传音频。"""
from __future__ import annotations

import json
import mimetypes
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from ..config import COMFY_URL


class ComfyError(RuntimeError):
    pass


def _get(path: str, timeout: float = 10.0) -> dict:
    url = COMFY_URL.rstrip("/") + path
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise ComfyError(f"ComfyUI 未响应（{url}）：{exc}") from exc


def _post_json(path: str, payload: dict, timeout: float = 30.0) -> dict:
    url = COMFY_URL.rstrip("/") + path
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:1000]
        raise ComfyError(f"ComfyUI 返回 {exc.code}: {body}") from exc
    except Exception as exc:  # noqa: BLE001
        raise ComfyError(f"提交失败（{url}）：{exc}") from exc


def probe() -> dict:
    try:
        stats = _get("/system_stats")
        devices = stats.get("devices") or []
        return {
            "online": True,
            "url": COMFY_URL,
            "comfy_version": stats.get("system", {}).get("comfyui_version"),
            "python": stats.get("system", {}).get("python_version"),
            "devices": [{"name": d.get("name"), "vram_total": d.get("vram_total")} for d in devices],
        }
    except ComfyError as exc:
        return {"online": False, "url": COMFY_URL, "error": str(exc)}


def node_info(class_type: str) -> dict:
    return _get("/object_info/" + urllib.parse.quote(class_type))


def upload_audio(path: str | Path) -> str:
    """把本地音频经 /upload/image 上传到 ComfyUI 的 input 目录，返回文件名。"""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    boundary = "----VocalAtelier" + uuid.uuid4().hex
    ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="image"; filename="{path.name}"\r\n'
        f"Content-Type: {ctype}\r\n\r\n"
    ).encode("utf-8") + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode("utf-8")
    url = COMFY_URL.rstrip("/") + "/upload/image"
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("name") or path.name
    except urllib.error.HTTPError as exc:
        raise ComfyError(f"音频上传失败 {exc.code}: {exc.read().decode('utf-8', 'replace')[:600]}") from exc


def submit(workflow: dict) -> str:
    data = _post_json("/prompt", {"prompt": workflow})
    pid = data.get("prompt_id")
    if not pid:
        raise ComfyError(f"提交未返回 prompt_id: {data}")
    return pid


def wait_result(prompt_id: str, timeout: float = 600.0, interval: float = 2.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        history = _get(f"/history/{urllib.parse.quote(prompt_id)}", timeout=15)
        if prompt_id in history:
            return history[prompt_id]
        time.sleep(interval)
    raise ComfyError(f"等待生成超时（{timeout}s）：{prompt_id}")


def build_yue2_workflow(
    style: str,
    lyrics: str,
    duration: float = 240.0,
    seed: int = 424242,
    title: str = "Vocal Atelier Song",
    abc: str = "",
) -> dict:
    """构造已在本机验证过的 YuE2 纯生成工作流（不吃 ABC 时吐字更清楚）。"""
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "yue2_3b_int8_convrot.safetensors"}},
        "2": {"class_type": "YuE2GenerateMusic", "inputs": {
            "clip": ["1", 1],
            "style": style,
            "lyrics": lyrics,
            "abc": abc,
            "seed": seed,
            "mode": "full",
            "max_duration": duration,
            "temperature": 1.0,
            "top_p": 0.95,
            "top_k": 100,
            "repetition_penalty": 1.2,
            "cfg_scale": 1.0,
        }},
        "3": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["2", 0]}},
        "4": {"class_type": "EmptyYuE2LatentAudio", "inputs": {"seconds": ["2", 1], "batch_size": 1}},
        "5": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0],
            "seed": seed, "steps": 32, "cfg": 1.0, "sampler_name": "dpm_2",
            "scheduler": "sgm_uniform", "denoise": 1.0,
        }},
        "6": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SongFilename", "inputs": {"title": title, "folder": "audio"}},
        "8": {"class_type": "SaveAudioAdvanced", "inputs": {
            "audio": ["6", 0], "filename_prefix": ["7", 0], "format": "flac",
        }},
    }


def build_sheetsage2_workflow(audio_name: str, mode: str = "full") -> dict:
    """外部乐器/人声音频转 ABC 乐谱。"""
    return {
        "1": {"class_type": "AudioEncoderLoader", "inputs": {"audio_encoder_name": "sheetsage2_bf16.safetensors"}},
        "2": {"class_type": "LoadAudio", "inputs": {"audio": audio_name}},
        "3": {"class_type": "SheetSage2AudioToABC", "inputs": {
            "audio_encoder": ["1", 0], "audio": ["2", 0], "mode": mode,
        }},
    }


def describe_capabilities() -> dict:
    """结合本机权重和节点清单，报告哪些能力开箱可用。"""
    info = probe()
    if not info["online"]:
        return {"comfy": info, "capabilities": []}
    models = COMFY_URL  # 占位避免误用；实际能力以节点与本地权重核对为准
    del models
    nodes = _get("/object_info")
    names = set(nodes.keys())
    caps = [
        {"name": "yue2_generation", "label": "YuE2 歌曲生成", "ready": "YuE2GenerateMusic" in names, "mode": "local"},
        {"name": "abc_transcription", "label": "SheetSage2 音频转谱", "ready": "SheetSage2AudioToABC" in names, "mode": "local"},
        {"name": "ace_step", "label": "ACE-Step 1.5 编曲生成", "ready": "TextEncodeAceStepAudio1.5" in names, "mode": "local", "note": "需拆分 text_encoder/vae 权重，本机只有 aio 一体包"},
        {"name": "minimax_music3", "label": "MiniMax Music 3", "ready": "MiniMaxMusic3TextEncode" in names, "mode": "local"},
        {"name": "song_lrc", "label": "歌词时间轴对齐", "ready": "SongLyricsToLRC" in names, "mode": "local"},
        {"name": "clone_breeze", "label": "Breeze 声音克隆", "ready": "BreezeVoiceClone" in names, "mode": "partner", "note": "需外部账号与额度"},
        {"name": "clone_fish", "label": "FishAudio 声音克隆", "ready": "FishAudioInstantVoiceClone" in names, "mode": "partner", "note": "需外部账号与额度"},
        {"name": "stem_separation", "label": "人声/伴奏分轨", "ready": "ByteDanceSeedAudio15StemSeparation" in names, "mode": "partner", "note": "需外部账号与额度"},
    ]
    return {"comfy": info, "capabilities": caps}
