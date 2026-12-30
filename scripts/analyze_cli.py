"""命令行分析：不启 Web 服务也能从音频生成声域档案。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.analysis.session import build_profile, get_protocol  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description="声域工坊 · 音频舒适区分析")
    ap.add_argument("audio", help="音频文件路径（wav/mp3/flac/m4a）")
    ap.add_argument("--mode", choices=["simple", "deep"], default="simple")
    ap.add_argument("--singer", default="默认歌手")
    ap.add_argument("--protocol", action="store_true", help="只打印该模式的采样引导步骤")
    ap.add_argument("--no-save", action="store_true", help="不写档案文件")
    args = ap.parse_args()

    if args.protocol:
        print(json.dumps(get_protocol(args.mode), ensure_ascii=False, indent=2))
        return

    profile = build_profile(args.singer, args.audio, args.mode, save=not args.no_save)
    print(json.dumps(profile, ensure_ascii=False, indent=2))
    if not profile["analysis"].get("ok"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
