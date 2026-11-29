"""Run the accounts service locally: uv run python run_local.py  (http://localhost:8790)."""
import sys
from pathlib import Path

import uvicorn

sys.path.insert(0, str(Path(__file__).parent / "server"))

if __name__ == "__main__":
    uvicorn.run("friday_cloud.app:app", host="127.0.0.1", port=8790)
