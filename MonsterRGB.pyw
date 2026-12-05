"""Windowless launcher entry point for Monster RGB Kontrol."""

import os
import sys

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)
os.chdir(APP_DIR)

from app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
