"""环境检测与按需下载安装器（全部产物落本项目，不改动外部目录）。

用法：
  python scripts/setup_env.py --check
  python scripts/setup_env.py --install whisper_medium
  python scripts/setup_env.py --bootstrap-venv
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.setup import check_environment, install_component  # noqa: E402


def bootstrap_venv() -> None:
    """在本项目内建独立 .venv（绕开 Windows 沙箱下 ensurepip 的 mkdtemp 权限坑）。"""
    venv = ROOT / ".venv"
    py = venv / "Scripts" / "python.exe"
    if not py.is_file():
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
    patch_dir = ROOT / "scripts" / "align"
    code = (
        f"import sys; sys.path.insert(0, r'{patch_dir}'); import sandbox_patch; import ensurepip; "
        "ensurepip._main(['--upgrade', '--default-pip'])"
    )
    subprocess.run([str(py), "-c", code], check=True)
    subprocess.run([str(py), "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")], check=True)
    print("项目内虚拟环境就绪：" + str(py))


def main() -> None:
    ap = argparse.ArgumentParser(description="声域工坊 · 环境检测与按需安装")
    ap.add_argument("--check", action="store_true", help="检测所有运行环境与外部配置")
    ap.add_argument("--install", choices=["whisper_small", "whisper_medium"], help="按需下载模型")
    ap.add_argument("--bootstrap-venv", action="store_true", help="在项目内建立独立虚拟环境并安装依赖")
    args = ap.parse_args()
    if args.bootstrap_venv:
        bootstrap_venv()
        return
    if args.install:
        print(json.dumps(install_component(args.install), ensure_ascii=False, indent=2))
        return
    print(json.dumps(check_environment(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
