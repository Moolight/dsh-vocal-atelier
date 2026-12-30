"""按需下载可选开源模型权重到本项目缓存（默认不联网）。

本机 huggingface.co 直连超时，脚本自动走 hf-mirror.com 并带浏览器 UA。
所有文件落在项目 .cache/ 下，不入库。
"""
from __future__ import annotations

import argparse
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache" / "optional_models"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"

PRESETS = {
    "whisper-medium": {
        "repo": "Systran/faster-whisper-medium",
        "files": ["config.json", "model.bin", "tokenizer.json", "vocabulary.txt"],
        "target": ROOT / ".cache" / "faster-whisper-medium",
        "desc": "faster-whisper medium（约 1.5 GB），中文歌词转写与词级对齐明显优于 small",
    },
}

OPTIONAL = {
    "crepe": "深度基频模型，与自研 YIN 交叉验证，提升伴奏/混响下音准",
    "basic-pitch": "Spotify 乐器转谱模型，用于外部吉他/键盘音频转 MIDI",
    "demucs": "本地人声/伴奏分轨，替代云端分轨节点",
    "parselmouth": "Praat pYIN 基频（pip 包，按项目 README 的安装说明安装）",
}


def mirror(url: str) -> str:
    return url.replace("https://huggingface.co/", "https://hf-mirror.com/")


def download(url: str, target: str | Path, retries: int = 4) -> Path:
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(mirror(url), headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=180) as resp, target.open("wb") as f:
                total = int(resp.headers.get("Content-Length") or 0)
                done = 0
                mark = 0
                while True:
                    chunk = resp.read(1024 * 512)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if total > 1048576 and done // (100 * 1048576) > mark:
                        mark = done // (100 * 1048576)
                        print(f"  {target.name}: {done / 1048576:.0f}/{total / 1048576:.0f} MB", flush=True)
            print(f"已下载：{target} ({target.stat().st_size / 1048576:.1f} MB)", flush=True)
            return target
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            print(f"下载 {target.name} 第 {attempt + 1} 次失败：{exc}，重试…", flush=True)
            time.sleep(2 ** attempt)
    raise RuntimeError(f"下载失败：{url} -> {last_err}")


def download_preset(key: str) -> None:
    if key not in PRESETS:
        raise SystemExit(f"未知预设：{key}，可选 {list(PRESETS)}")
    p = PRESETS[key]
    base = "https://hf-mirror.com/" + p["repo"] + "/resolve/main/"
    for name in p["files"]:
        dst = p["target"] / name
        req = urllib.request.Request(mirror(base + name), headers={"User-Agent": UA}, method="HEAD")
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                size = int(r.headers.get("Content-Length") or 0)
            if dst.is_file() and dst.stat().st_size == size and size > 0:
                print(f"已存在，跳过：{dst.name} ({size / 1048576:.1f} MB)", flush=True)
                continue
        except Exception as exc:  # noqa: BLE001
            print(f"HEAD 失败，直接下载：{name} ({exc})", flush=True)
        try:
            download(base + name, dst)
        except Exception as exc:  # noqa: BLE001
            # Whisper 多语言词表在 small / medium 间通用，镜像 502 时可复用本机 small 的词表
            local_vocab = ROOT / ".cache" / "faster-whisper-small" / name
            if name == "vocabulary.txt" and local_vocab.is_file():
                import shutil
                shutil.copyfile(local_vocab, dst)
                print(f"镜像失败，复用本机 small 词表：{dst}", flush=True)
            else:
                raise exc
    (p["target"] / ".ready").write_text("ok\n", encoding="utf-8")
    print("模型就绪：" + str(p["target"]), flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description="声域工坊 · 可选模型按需下载器")
    ap.add_argument("--list", action="store_true", help="列出已授权的可选模型")
    ap.add_argument("--model", help="下载内置预设模型，例如 whisper-medium")
    ap.add_argument("--url", help="模型直链（huggingface.co / github releases 等）")
    ap.add_argument("--name", help="保存文件名")
    args = ap.parse_args()
    if args.list or (not args.url and not args.model):
        print("已获授权按需下载（只落本项目 .cache/，不入库）：")
        for k, v in OPTIONAL.items():
            print(f"  - {k}: {v}")
        print("\n内置预设：")
        for k, v in PRESETS.items():
            print(f"  - {k}: {v['desc']}")
        print("\n用法：python scripts/fetch_optional_models.py --model whisper-medium")
        print("      python scripts/fetch_optional_models.py --url <模型直链> --name <文件名>")
        return
    if args.model:
        download_preset(args.model)
        return
    if not args.name:
        raise SystemExit("使用 --url 时必须同时给 --name")
    download(args.url, CACHE / Path(args.name).name)


if __name__ == "__main__":
    main()
