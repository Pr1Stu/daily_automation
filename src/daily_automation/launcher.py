#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Launcher for the local Daily Automation UI and backend tasks."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parents[2]


def start_cef(shell: str = "browser") -> int:
    root = project_root()
    app_file = root / "app.py"
    if not app_file.exists():
        print(f"[ERROR] Missing UI entry: {app_file}")
        return 1

    print("[INFO] Starting Daily Automation local UI.")
    return subprocess.call([sys.executable, str(app_file), "--shell", shell], cwd=str(root))


def start_web(port: int = 8501) -> int:
    print(f"[INFO] The Streamlit web server was replaced by the local UI. Ignoring legacy port {port}.")
    return start_cef()


def run_task(mode: str = "all") -> int:
    root = project_root()
    script = root / "daily_assistant.py"
    return subprocess.call([sys.executable, str(script), mode], cwd=str(root))


def main() -> int:
    if len(sys.argv) > 1:
        command = sys.argv[1].lower()
        if command in {"web", "serve", "start", "desktop"}:
            return start_cef()
        if command == "cef":
            return start_cef("cef")
        if command in {"all", "crawl", "remind"}:
            return run_task(command)

    print("Daily Automation")
    print("1. 启动本地界面（macOS 优先兼容）")
    print("2. 运行完整任务")
    print("3. 只生成学术简报")
    print("4. 只检查提醒")
    print("5. 退出")

    while True:
        choice = input("请选择 [1-5]: ").strip()
        if choice == "1":
            return start_web()
        if choice == "2":
            return run_task("all")
        if choice == "3":
            return run_task("crawl")
        if choice == "4":
            return run_task("remind")
        if choice == "5":
            return 0
        print("无效选择，请输入 1-5。")


if __name__ == "__main__":
    raise SystemExit(main())
