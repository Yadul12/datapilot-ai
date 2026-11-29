"""Vercel Python Serverless Function entrypoint exposing DataPilot AI FastAPI app."""

from __future__ import annotations

import os
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("VERCEL_SERVERLESS", "1")

from app.main import app  # noqa: E402, F401
