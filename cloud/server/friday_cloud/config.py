"""Configuration from environment variables (set them in Vercel; never commit secrets).

PUBLIC_URL            https://friday.hamzadaniyal.com (used in emails and OAuth redirects)
DATABASE_URL          Neon Postgres URL (SQLite file when unset: local development)
SECRET_KEY            long random string (signs OAuth state)
SMTP_USER             your Gmail address
SMTP_PASSWORD         a Gmail *App Password* (Google Account > Security > App passwords)
SMTP_FROM             optional display sender, e.g. "Friday <you@gmail.com>"
GOOGLE_CLIENT_ID      Google OAuth web client (optional: Google sign-in hidden without it)
GOOGLE_CLIENT_SECRET
INSTALLER_URL         link to the Windows installer (e.g. a GitHub release asset)
GEMINI_API_KEY        Google AI Studio key: web chat and the desktop app's fallback when its
                      local AI is offline (optional: cloud chat is off without it)
GEMINI_MODEL          default gemini-flash-latest
AI_DAILY_LIMIT        cloud-model messages per account per day (default 100; guests get a third)
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    public_url: str
    secret_key: str
    smtp_user: str
    smtp_password: str
    smtp_from: str
    google_client_id: str
    google_client_secret: str
    installer_url: str
    secure_cookies: bool
    gemini_api_key: str = ""
    gemini_model: str = "gemini-flash-latest"
    ai_daily_limit: int = 100

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def ai_enabled(self) -> bool:
        return bool(self.gemini_api_key)

    @property
    def email_enabled(self) -> bool:
        return bool(self.smtp_user and self.smtp_password)


def load() -> Config:
    public = os.environ.get("PUBLIC_URL", "http://localhost:8790").rstrip("/")
    user = os.environ.get("SMTP_USER", "")
    return Config(
        public_url=public,
        secret_key=os.environ.get("SECRET_KEY", "dev-only-insecure-key"),
        smtp_user=user,
        smtp_password=os.environ.get("SMTP_PASSWORD", "").replace(" ", ""),
        smtp_from=os.environ.get("SMTP_FROM", f"Friday <{user}>" if user else "Friday"),
        google_client_id=os.environ.get("GOOGLE_CLIENT_ID", ""),
        google_client_secret=os.environ.get("GOOGLE_CLIENT_SECRET", ""),
        installer_url=os.environ.get("INSTALLER_URL", ""),
        secure_cookies=public.startswith("https://"),
        gemini_api_key=os.environ.get("GEMINI_API_KEY", "").strip(),
        gemini_model=os.environ.get("GEMINI_MODEL", "").strip() or "gemini-flash-latest",
        ai_daily_limit=int(os.environ.get("AI_DAILY_LIMIT", "100") or 100),
    )


config = load()
