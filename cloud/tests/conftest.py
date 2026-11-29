import os
import tempfile
from pathlib import Path

# Before friday_cloud is imported: a throwaway SQLite DB and a test public URL.
os.environ["DATABASE_URL"] = f"sqlite:///{Path(tempfile.mkdtemp()) / 'cloud.db'}"
os.environ["PUBLIC_URL"] = "http://testserver"
os.environ.pop("SMTP_USER", None)
