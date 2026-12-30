"""可选大模型接入：本地 Qwen GGUF（按设备推荐）+ OpenAI 兼容 API 配置、用量与余额。"""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from .config import ROOT, SETTINGS_DIR, ensure_dirs
from .creation.lyricist import check_lyrics_budget

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
CACHE = ROOT / ".cache" / "llm"
MODELS_DIR = CACHE / "models"
RUNTIME_DIR = CACHE / "runtime"
CONFIG_PATH = lambda: SETTINGS_DIR / "llm.json"  # noqa: E731
USAGE_PATH = lambda: SETTINGS_DIR / "llm_usage.json"  # noqa: E731

DEFAULT_CONFIG = {
    "mode": "off",  # off | local | api
    "api": {
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-chat",
        "api_key": "",
        "balance_path": "/user/balance",
        "temperature": 0.8,
        "max_tokens": 1200,
    },
    "local": {"model": "", "context": 4096},
}

MODELS = {
    "qwen2.5-0.5b": {
        "label": "Qwen2.5-0.5B-Instruct · Q4_K_M（约 0.4 GB，极低配/快速测试）", "size_gb": 0.4,
        "repo": "Qwen/Qwen2.5-0.5B-Instruct-GGUF",
        "files": ["qwen2.5-0.5b-instruct-q4_k_m.gguf"], "min_ram": 4,
    },
    "qwen2.5-3b": {
        "label": "Qwen2.5-3B-Instruct · Q4_K_M（约 1.9 GB）", "size_gb": 1.9,
        "repo": "Qwen/Qwen2.5-3B-Instruct-GGUF",
        "files": ["qwen2.5-3b-instruct-q4_k_m.gguf"], "min_ram": 8,
    },
    "qwen2.5-7b": {
        "label": "Qwen2.5-7B-Instruct · Q4_K_M（约 4.7 GB）", "size_gb": 4.7,
        "repo": "Qwen/Qwen2.5-7B-Instruct-GGUF",
        "files": ["qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf", "qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf"],
        "min_ram": 12,
    },
    "qwen2.5-14b": {
        "label": "Qwen2.5-14B-Instruct · Q4_K_M（约 9.0 GB）", "size_gb": 9.0,
        "repo": "Qwen/Qwen2.5-14B-Instruct-GGUF",
        "files": ["qwen2.5-14b-instruct-q4_k_m-00001-of-00003.gguf", "qwen2.5-14b-instruct-q4_k_m-00002-of-00003.gguf", "qwen2.5-14b-instruct-q4_k_m-00003-of-00003.gguf"],
        "min_ram": 24,
    },
}

DOWNLOADS: dict[str, dict] = {}
LOCAL_STATE: dict = {"proc": None, "port": None, "model": None}
LAST_BALANCE: dict | None = None


def _mirror(url: str) -> str:
    return url.replace("https://huggingface.co/", "https://hf-mirror.com/")


def _merge(base: dict, override: dict) -> dict:
    out = json.loads(json.dumps(base))
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config() -> dict:
    ensure_dirs()
    try:
        p = CONFIG_PATH()
        if p.is_file():
            return _merge(DEFAULT_CONFIG, json.loads(p.read_text(encoding="utf-8")))
    except Exception:  # noqa: BLE001
        pass
    return _merge(DEFAULT_CONFIG, {})


def save_config(patch: dict) -> dict:
    cfg = load_config()
    if "api" in patch:
        api = dict(cfg["api"])
        for k, v in (patch.get("api") or {}).items():
            if k == "api_key" and v == "":
                continue  # 空字符串表示不修改
            if k == "api_key" and v is None:
                api[k] = ""
            else:
                api[k] = v
        cfg["api"] = api
    for k in ("mode", "local"):
        if k in patch:
            cfg[k] = _merge(cfg.get(k, {}), patch[k]) if isinstance(patch[k], dict) else patch[k]
    CONFIG_PATH().write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


def clear_api_key() -> dict:
    cfg = load_config()
    cfg["api"]["api_key"] = ""
    CONFIG_PATH().write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


def _load_usage() -> dict:
    ensure_dirs()
    try:
        p = USAGE_PATH()
        if p.is_file():
            return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        pass
    return {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "history": []}


def _record_usage(provider: str, model: str, usage: dict) -> dict:
    data = _load_usage()
    pt = int(usage.get("prompt_tokens") or 0)
    ct = int(usage.get("completion_tokens") or 0)
    tt = int(usage.get("total_tokens") or pt + ct)
    data["calls"] = int(data.get("calls") or 0) + 1
    data["prompt_tokens"] = int(data.get("prompt_tokens") or 0) + pt
    data["completion_tokens"] = int(data.get("completion_tokens") or 0) + ct
    data["total_tokens"] = int(data.get("total_tokens") or 0) + tt
    data.setdefault("history", []).append({
        "at": time.strftime("%Y-%m-%d %H:%M:%S"), "provider": provider, "model": model,
        "prompt_tokens": pt, "completion_tokens": ct, "total_tokens": tt,
    })
    data["history"] = data["history"][-100:]
    USAGE_PATH().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def _ram_gb() -> float:
    try:
        if os.name == "nt":
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            st = MEMORYSTATUSEX()
            st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
            return round(st.ullTotalPhys / (1024 ** 3), 1)
    except Exception:  # noqa: BLE001
        pass
    return 0.0


def _vram_gb() -> float:
    try:
        from .creation.comfy_bridge import probe
        p = probe()
        if p.get("online"):
            vals = [d.get("vram_total") or 0 for d in p.get("devices", [])]
            if vals:
                return round(max(vals) / (1024 ** 3), 1)
    except Exception:  # noqa: BLE001
        pass
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5)
        if out.returncode == 0 and out.stdout.strip():
            return round(max(float(x) for x in out.stdout.split() if x.replace(".", "").isdigit()) / 1024, 1)
    except Exception:  # noqa: BLE001
        pass
    return 0.0


def detect_device() -> dict:
    ram = _ram_gb()
    vram = _vram_gb()
    cores = os.cpu_count() or 4
    if vram >= 10 or ram >= 48:
        rec = "qwen2.5-14b"
    elif vram >= 6 or ram >= 16:
        rec = "qwen2.5-7b"
    elif ram >= 8:
        rec = "qwen2.5-3b"
    else:
        rec = "qwen2.5-0.5b"
    return {
        "ram_gb": ram, "vram_gb": vram, "cpu_cores": cores,
        "recommended": rec,
        "reason": f"内存 {ram} GB / 显存 {vram} GB / {cores} 核 → 推荐 {MODELS[rec]['label']}",
    }


def _model_dir(mid: str) -> Path:
    return MODELS_DIR / mid


def model_installed(mid: str) -> bool:
    d = _model_dir(mid)
    return (d / ".ready").is_file() and all((d / f).is_file() for f in MODELS[mid]["files"])


def _model_entry(mid: str) -> Path:
    return _model_dir(mid) / MODELS[mid]["files"][0]


def runtime_exe() -> Path | None:
    for rel in ("llama-server.exe", "llama-server", "bin/llama-server.exe"):
        p = RUNTIME_DIR / rel
        if p.is_file():
            return p
    for p in RUNTIME_DIR.rglob("llama-server.exe") if RUNTIME_DIR.is_dir() else []:
        return p
    return None


def _download(url: str, dst: Path, comp: str | None = None, retries: int = 4) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    last = None
    for attempt in range(retries):
        try:
            pos = dst.stat().st_size if dst.is_file() else 0
            headers = {"User-Agent": UA}
            if pos > 0:
                headers["Range"] = f"bytes={pos}-"
            req = urllib.request.Request(_mirror(url), headers=headers)
            try:
                r = urllib.request.urlopen(req, timeout=180)
            except urllib.error.HTTPError as exc:
                if exc.code == 416 and pos > 0:
                    return  # 已经是完整文件
                raise
            with r:
                if r.status == 200 and pos > 0:
                    mode, done = "wb", 0  # 服务端不支持断点续传，重下
                else:
                    mode, done = "ab", pos
                total = int(r.headers.get("Content-Length") or 0) + done
                with dst.open(mode) as f:
                    while True:
                        chunk = r.read(1024 * 512)
                        if not chunk:
                            break
                        f.write(chunk)
                        done += len(chunk)
                        if comp:
                            DOWNLOADS[comp].update({"done": done, "total": total})
            return
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(2 ** attempt)
    raise RuntimeError(f"下载失败 {url}: {last}")


def _github_llama_asset() -> tuple[str, str]:
    """找到最新带 Windows CPU x64 二进制的 llama.cpp release。"""
    req = urllib.request.Request("https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=15",
                                 headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        rels = json.loads(r.read().decode("utf-8"))
    for rel in rels:
        for a in rel.get("assets", []):
            n = a["name"].lower()
            if "llama-" in n and "win-cpu-x64" in n and n.endswith(".zip"):
                return a["browser_download_url"], a["name"]
    raise RuntimeError("没有找到 llama.cpp Windows CPU 发行包")


def _download_runtime(comp: str) -> None:
    url, name = _github_llama_asset()
    tmp = CACHE / "runtime.zip"
    _download(url, tmp, comp)
    if RUNTIME_DIR.exists():
        shutil.rmtree(RUNTIME_DIR)
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(tmp) as zf:
        zf.extractall(RUNTIME_DIR)
    tmp.unlink(missing_ok=True)
    # 有些压缩包多套一层目录，统一找 exe
    exe = None
    for p in RUNTIME_DIR.rglob("llama-server.exe"):
        exe = p
        break
    if not exe:
        # 少数包只带 llama-cli，尝试用 llama-cli 也可做 server？不支持，直接报错
        raise RuntimeError("运行时里没有 llama-server.exe")
    (RUNTIME_DIR / ".ready").write_text("ok\n", encoding="utf-8")


def _download_model(comp: str, mid: str) -> None:
    m = MODELS[mid]
    d = _model_dir(mid)
    d.mkdir(parents=True, exist_ok=True)
    base = "https://hf-mirror.com/" + m["repo"] + "/resolve/main/"
    for i, f in enumerate(m["files"]):
        dst = d / f
        if dst.is_file() and dst.stat().st_size > 1024 * 1024:
            continue
        _download(base + urllib.parse.quote(f), dst, comp)
        DOWNLOADS[comp]["files_done"] = i + 1
    (d / ".ready").write_text("ok\n", encoding="utf-8")


def start_download(component: str) -> dict:
    ensure_dirs()
    if component in DOWNLOADS and DOWNLOADS[component]["status"] == "running":
        return DOWNLOADS[component]
    if component != "runtime" and component not in MODELS:
        raise ValueError(f"未知下载项：{component}")
    DOWNLOADS[component] = {"status": "running", "done": 0, "total": 0, "error": None, "started": time.time()}

    def worker() -> None:
        try:
            if component == "runtime":
                _download_runtime(component)
            else:
                _download_model(component, component)
            DOWNLOADS[component]["status"] = "done"
        except Exception as exc:  # noqa: BLE001
            DOWNLOADS[component]["status"] = "error"
            DOWNLOADS[component]["error"] = str(exc)

    threading.Thread(target=worker, daemon=True).start()
    return DOWNLOADS[component]


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _http_json(url: str, payload: dict | None = None, headers: dict | None = None, timeout: float = 120) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    h = {"Content-Type": "application/json; charset=utf-8", "User-Agent": UA}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h, method="POST" if payload is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _api_base(base_url: str) -> str:
    b = (base_url or "").rstrip("/")
    if not b:
        raise ValueError("没有填写 API base_url")
    return b


def _chat_api(cfg: dict, messages: list[dict], max_tokens: int | None = None) -> dict:
    api = cfg["api"]
    key = api.get("api_key") or ""
    if not key:
        raise ValueError("还没有填写 API key")
    base = _api_base(api.get("base_url"))
    payload = {
        "model": api.get("model") or "deepseek-chat",
        "messages": messages,
        "temperature": float(api.get("temperature") or 0.8),
        "max_tokens": int(max_tokens or api.get("max_tokens") or 1200),
    }
    headers = {"Authorization": "Bearer " + key}
    last = None
    for path in ("/chat/completions", "/v1/chat/completions"):
        try:
            data = _http_json(base + path, payload, headers)
            break
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code in (404, 405):
                continue
            body = exc.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"API 返回 {exc.code}: {body}") from exc
    else:
        raise RuntimeError(f"API 请求失败：{last}")
    usage = data.get("usage") or {}
    if not usage:
        text = json.dumps(messages, ensure_ascii=False)
        reply = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        usage = {"prompt_tokens": max(1, len(text) // 4), "completion_tokens": max(1, len(reply) // 4)}
    _record_usage("api", payload["model"], usage)
    return data


def stop_local() -> None:
    proc = LOCAL_STATE.get("proc")
    if proc and proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass
    LOCAL_STATE.update({"proc": None, "port": None, "model": None})


def ensure_local() -> tuple[int, str]:
    cfg = load_config()
    mid = cfg["local"].get("model") or ""
    if not mid:
        dev = detect_device()
        mid = dev["recommended"]
    if mid not in MODELS or not model_installed(mid):
        raise RuntimeError(f"本地模型 {mid} 尚未下载，请先在设置页下载")
    exe = runtime_exe()
    if not exe:
        raise RuntimeError("本地 LLM 运行时（llama-server）尚未下载，请先在设置页下载运行时")
    if LOCAL_STATE.get("proc") and LOCAL_STATE["proc"].poll() is None and LOCAL_STATE.get("model") == mid:
        return LOCAL_STATE["port"], mid
    stop_local()
    port = _free_port()
    cmd = [str(exe), "-m", str(_model_entry(mid)), "--host", "127.0.0.1", "--port", str(port),
           "-c", str(int(cfg["local"].get("context") or 4096)), "-t", str(max(2, (os.cpu_count() or 4) - 1))]
    log_path = CACHE / "llama-server.log"
    log = open(log_path, "a", encoding="utf-8", errors="replace")
    proc = subprocess.Popen(cmd, cwd=str(exe.parent), stdout=log, stderr=log,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    deadline = time.time() + 180
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"本地 LLM 进程退出（{proc.returncode}），详见 {log_path}")
        try:
            _http_json(f"http://127.0.0.1:{port}/health", timeout=2)
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    else:
        proc.terminate()
        raise RuntimeError("本地 LLM 启动超时（模型较大时首次加载较慢）")
    LOCAL_STATE.update({"proc": proc, "port": port, "model": mid})
    return port, mid


def _chat_local(cfg: dict, messages: list[dict], max_tokens: int | None = None) -> dict:
    port, mid = ensure_local()
    payload = {
        "model": mid,
        "messages": messages,
        "temperature": float(cfg["api"].get("temperature") or 0.8),
        "max_tokens": int(max_tokens or cfg["api"].get("max_tokens") or 900),
    }
    data = _http_json(f"http://127.0.0.1:{port}/v1/chat/completions", payload, timeout=600)
    usage = data.get("usage") or {}
    if not usage:
        text = json.dumps(messages, ensure_ascii=False)
        reply = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        usage = {"prompt_tokens": max(1, len(text) // 4), "completion_tokens": max(1, len(reply) // 4)}
    _record_usage("local", mid, usage)
    return data


def chat(messages: list[dict], max_tokens: int | None = None) -> dict:
    cfg = load_config()
    mode = cfg.get("mode") or "off"
    if mode == "api":
        return _chat_api(cfg, messages, max_tokens)
    if mode == "local":
        return _chat_local(cfg, messages, max_tokens)
    raise RuntimeError("大模型未启用（设置页选择「本地 Qwen」或「网络 API」）")


def is_ready() -> bool:
    cfg = load_config()
    mode = cfg.get("mode") or "off"
    if mode == "api":
        return bool(cfg["api"].get("api_key") and cfg["api"].get("base_url"))
    if mode == "local":
        mid = cfg["local"].get("model") or detect_device()["recommended"]
        return model_installed(mid) and runtime_exe() is not None
    return False


def fetch_balance(force: bool = True) -> dict:
    global LAST_BALANCE
    cfg = load_config()
    if (cfg.get("mode") or "off") != "api":
        return {"supported": False, "message": "当前未启用网络 API"}
    key = cfg["api"].get("api_key") or ""
    if not key:
        return {"supported": False, "message": "尚未填写 API key"}
    base = _api_base(cfg["api"].get("base_url"))
    path = cfg["api"].get("balance_path") or "/user/balance"
    try:
        data = _http_json(base + path, headers={"Authorization": "Bearer " + key}, timeout=20)
    except urllib.error.HTTPError as exc:
        if exc.code in (404, 405):
            res = {"supported": False, "message": "该服务商未提供余额查询接口（仅显示 token 用量）"}
            LAST_BALANCE = res
            return res
        return {"supported": False, "message": f"余额查询失败：HTTP {exc.code}"}
    except Exception as exc:  # noqa: BLE001
        return {"supported": False, "message": f"余额查询失败：{exc}"}
    res: dict = {"supported": True, "raw": data}
    infos = data.get("balance_infos") if isinstance(data, dict) else None
    if infos:
        first = infos[0]
        res.update({
            "currency": first.get("currency") or "",
            "total_balance": first.get("total_balance"),
            "granted_balance": first.get("granted_balance"),
            "topped_up_balance": first.get("topped_up_balance"),
        })
    elif isinstance(data, dict) and "total_balance" in data:
        res.update({"currency": data.get("currency") or "", "total_balance": data.get("total_balance")})
    else:
        res = {"supported": False, "message": "返回格式无法识别", "raw": data}
    LAST_BALANCE = res
    return res


def status() -> dict:
    dev = detect_device()
    cfg = load_config()
    usage = _load_usage()
    api_key = cfg["api"].get("api_key") or ""
    models = []
    for mid, m in MODELS.items():
        dl = DOWNLOADS.get(mid)
        models.append({
            "id": mid, "label": m["label"], "size_gb": m["size_gb"],
            "installed": model_installed(mid), "recommended": mid == dev["recommended"],
            "downloading": bool(dl and dl.get("status") == "running"),
            "progress": dict(dl) if dl else None,
        })
    rt = DOWNLOADS.get("runtime")
    return {
        "device": dev,
        "models": models,
        "runtime": {
            "installed": runtime_exe() is not None,
            "exe": str(runtime_exe()) if runtime_exe() else None,
            "downloading": bool(rt and rt.get("status") == "running"),
            "progress": dict(rt) if rt else None,
        },
        "config": {
            "mode": cfg.get("mode") or "off",
            "api": {
                "base_url": cfg["api"].get("base_url") or "",
                "model": cfg["api"].get("model") or "",
                "balance_path": cfg["api"].get("balance_path") or "",
                "temperature": cfg["api"].get("temperature"),
                "max_tokens": cfg["api"].get("max_tokens"),
                "key_set": bool(api_key), "key_tail": api_key[-4:] if len(api_key) >= 4 else "",
            },
            "local": cfg.get("local") or {},
        },
        "usage": usage,
        "balance": LAST_BALANCE,
        "local_running": bool(LOCAL_STATE.get("proc") and LOCAL_STATE["proc"].poll() is None),
    }


def _extract_lyrics(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = "\n".join(line for line in text.splitlines() if not line.strip().startswith("```")).strip()
    return text + ("\n" if not text.endswith("\n") else "")


def generate_lyrics_llm(melody: dict, mood: str = "温柔", lang: str = "zh", seed: int = 0) -> dict:
    """让已配置的大模型按旋律音符位写词，写完后强制跑本地预算校验。"""
    parts = []
    for sec in melody.get("section_map") or []:
        tag = sec["section"]
        if tag == "Intro":
            continue
        start, end = sec["start_beat"], sec["start_beat"] + sec["bars"] * 4
        notes = melody.get("notes") or []
        slots = [sum(1 for n in notes if b <= n["start_beat"] < b + 4) for b in range(int(start), int(end), 4)]
        slots = [x for x in slots if x > 0]
        if slots:
            parts.append(f"[{tag}] 共 {sum(slots)} 个音符位；逐行（每 4 拍一行）音节上限：{slots}")
    system = (
        "你是中文流行歌词作者。严格按给定段落与每行音节上限写词，只输出歌词文本，"
        "使用 [Verse] [Chorus] [Bridge] [Outro] 标签；不要解释，不要输出代码块。"
        "每行音节数尽量接近上限的 85%–100%，不要超。"
    )
    user = f"主题/情绪：{mood}。语言：{lang}。\n{chr(10).join(parts)}\n请直接输出完整歌词。"
    data = chat([{"role": "system", "content": system}, {"role": "user", "content": user}], max_tokens=1200)
    text = _extract_lyrics(data.get("choices", [{}])[0].get("message", {}).get("content", ""))
    if not text.strip():
        raise RuntimeError("大模型没有返回歌词内容")
    budget = check_lyrics_budget(text, melody, lang)
    if not budget.get("ok"):
        # 让大模型按问题再修一次（一次机会），仍不合格则报错交由调用方回退模板
        fix_user = (f"上一版歌词音节预算不合格：{'; '.join(budget.get('issues') or [])}。"
                    f"请在不改变段落标签的前提下修正，仍然只输出歌词：\n{text}")
        data = chat([{"role": "system", "content": system}, {"role": "user", "content": fix_user}], max_tokens=1200)
        text = _extract_lyrics(data.get("choices", [{}])[0].get("message", {}).get("content", ""))
        budget = check_lyrics_budget(text, melody, lang)
    return {"lyrics": text, "budget": budget, "ok": bool(budget.get("ok"))}
