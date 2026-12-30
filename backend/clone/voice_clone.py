"""歌手克隆：舒适区约束 + 多后端适配器（本地优先，云端默认关闭）。"""
from __future__ import annotations

from pathlib import Path

from ..creation.comfy_bridge import _get

PROVIDERS = [
    {
        "id": "reference_guided",
        "label": "声域引导（本地、零凭据）",
        "mode": "local",
        "description": "把歌手声域档案写进生成提示与音高约束，先保证『写得能唱』；不复制音色。",
    },
    {
        "id": "spark_tts_local",
        "label": "Spark-TTS 本地声线参考",
        "mode": "local",
        "description": "用本机 ComfyUI 已装的 Spark-TTS-0.5B 做说话声线参考；适合对白/口白，不等同歌唱克隆。",
    },
    {
        "id": "breeze_clone",
        "label": "Breeze 声音克隆（云端节点）",
        "mode": "partner",
        "description": "ComfyUI partner 节点，需账号与额度；默认不调用。",
    },
    {
        "id": "fish_audio_clone",
        "label": "FishAudio Instant 克隆（云端节点）",
        "mode": "partner",
        "description": "ComfyUI partner 节点，需账号与额度；默认不调用。",
    },
    {
        "id": "elevenlabs_clone",
        "label": "ElevenLabs 即时克隆（云端节点）",
        "mode": "partner",
        "description": "ComfyUI partner 节点，需账号与额度；默认不调用。",
    },
]

NODE_MAP = {
    "breeze_clone": "BreezeVoiceClone",
    "fish_audio_clone": "FishAudioInstantVoiceClone",
    "elevenlabs_clone": "ElevenLabsInstantVoiceClone",
    "spark_tts_local": "SparkTTSClone",
}


def list_providers() -> list[dict]:
    try:
        names = set(_get("/object_info", timeout=8).keys())
    except Exception:  # noqa: BLE001
        names = set()
    out = []
    for p in PROVIDERS:
        item = dict(p)
        if p["id"] in NODE_MAP:
            node = NODE_MAP[p["id"]]
            item["comfy_node"] = node
            item["node_present"] = node in names
            if p["mode"] == "partner":
                item["enabled_by_default"] = False
        else:
            item["enabled_by_default"] = True
        out.append(item)
    return out


def compose_voice_prompt(profile: dict, extra: str = "") -> str:
    """把声域档案翻译成生成模型听得懂的约束句。"""
    a = profile.get("analysis", {})
    if not a.get("ok"):
        return extra
    rng = a.get("comfortable_range", "未知")
    usable = a.get("usable_range", "未知")
    passaggio = (a.get("passaggio") or {}).get("name", "未明显检出")
    keys = "/".join(k["key"] for k in (a.get("recommended_keys") or [])[:2])
    return (
        f"Vocal range comfort zone {rng}, usable up to {usable}; "
        f"avoid sustained notes around the register transition at {passaggio}; "
        f"preferred keys {keys}. Keep phrases within comfortable tessitura."
        + (f" {extra}" if extra else "")
    )


def build_local_clone_workflow(
    text: str,
    ref_audio_name: str | None = None,
    ref_text: str = "",
    speaker: str = "婷婷哼唱",
    seed: int = 42,
) -> dict:
    """构造本机 Spark-TTS 声音克隆工作流（权重已在本机 ComfyUI/models/tts/Spark-TTS-0.5B）。"""
    clone = {
        "class_type": "SparkTTSClone",
        "inputs": {
            "text": text,
            "cloned_speaker": speaker,
            "temperature": 0.8,
            "top_k": 50,
            "top_p": 0.95,
            "max_new_tokens": 3000,
            "do_sample": True,
            "unload_model": True,
            "seed": seed,
        },
    }
    wf: dict = {"1": clone, "2": {"class_type": "SaveAudioAdvanced", "inputs": {
        "audio": ["1", 0], "filename_prefix": "vocal_atelier_clone", "format": "flac",
    }}}
    if ref_audio_name:
        wf["3"] = {"class_type": "LoadAudio", "inputs": {"audio": ref_audio_name}}
        clone["inputs"]["custom_clone_audio"] = ["3", 0]
        if ref_text:
            clone["inputs"]["custom_clone_text"] = ref_text
    return wf


def prepare_clone(
    profile: dict,
    provider: str = "reference_guided",
    ref_audio: str | Path | None = None,
    text: str = "",
    allow_partner: bool = False,
) -> dict:
    """准备一次克隆/声域引导任务；云端节点需显式 allow_partner=True。"""
    p = next((x for x in PROVIDERS if x["id"] == provider), None)
    if p is None:
        raise ValueError(f"未知克隆后端：{provider}")
    if p["mode"] == "partner" and not allow_partner:
        return {
            "ok": False,
            "reason": "云端克隆节点默认关闭。确认账号与额度后传 allow_partner=true 才会提交。",
            "provider": p,
            "voice_prompt": compose_voice_prompt(profile),
        }
    if provider != "reference_guided" and not ref_audio:
        return {
            "ok": False,
            "reason": "需要 10–30 秒干净人声参考音频（无伴奏、无混响）。",
            "provider": p,
            "voice_prompt": compose_voice_prompt(profile),
        }
    return {
        "ok": True,
        "provider": p,
        "ref_audio": str(ref_audio) if ref_audio else None,
        "text": text,
        "voice_prompt": compose_voice_prompt(profile),
        "node": NODE_MAP.get(provider),
        "note": "先做声域约束再做音色克隆，避免出来的声音像本人却唱不上去。",
    }
