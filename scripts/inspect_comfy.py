"""只读盘点：本机 Comfy 音频/克隆能力与权重。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.creation.comfy_bridge import describe_capabilities  # noqa: E402


def main() -> None:
    print(json.dumps(describe_capabilities(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
