# Vercel entry point of the "api" service (entrypoint api.index:app in vercel.json).
# Every /api/* request reaches it with the path unchanged, matching the /api/... routes.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

from friday_cloud.app import app  # noqa: E402,F401
