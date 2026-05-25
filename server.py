#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Compatibility entry for the Daily Automation API server."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from daily_automation_server.__main__ import main  # noqa: E402


if __name__ == "__main__":
    main()

