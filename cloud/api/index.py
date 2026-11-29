# Vercel entry point: every /api/* request is routed here (see vercel.json).
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

from friday_cloud.app import app  # noqa: E402,F401
