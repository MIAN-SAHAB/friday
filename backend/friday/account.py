"""Friday account (always-online sign-in) for the desktop app.

- The account lives on the Friday Cloud service (cloud/), e.g. https://friday.hamzadaniyal.com.
- Signing in: the HUD opens <cloud>/api/device/authorize in the browser; after login the site
  redirects to http://127.0.0.1:<port>/api/account/callback?token=...&state=... and the device
  token is stored in secrets/account.json (only on this PC).
- Every start verifies the token online (/api/me). No valid account -> Friday starts "locked"
  (sign-in screen only, no models loaded). Server unreachable -> locked with a retry button.
- Each account has its own data folder: data/accounts/<user id>/ (chats, memory, environments,
  calendar sign-in). The first account on a PC adopts the data that existed before accounts.
- Onboarding answers become Friday's picture of the user (system prompt); environments sync
  with the account (names; trusted folders stay per PC).
"""

from __future__ import annotations

import json
import logging
import secrets
import shutil
import socket
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx

from friday.config import Settings

log = logging.getLogger(__name__)

LEGACY_ITEMS = ("friday.db", "chroma", "prefs.json", "images", "dev_backups", "sandbox")


@dataclass
class AccountState:
    status: str = "signed_out"          # signed_in | signed_out | offline | error
    message: str = ""
    user: dict[str, Any] = field(default_factory=dict)
    profile: dict[str, Any] = field(default_factory=dict)
    environments: list[dict[str, Any]] = field(default_factory=list)

    @property
    def signed_in(self) -> bool:
        return self.status == "signed_in"

    def public(self) -> dict[str, Any]:
        return {"status": self.status, "message": self.message,
                "user": ({k: self.user.get(k) for k in ("id", "email", "name", "google", "guest")}
                         if self.user else None),
                "profile": self.profile}


class AccountService:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        self.settings = settings
        self.cfg = settings.account
        self.base = self.cfg.cloud_url.rstrip("/")
        self.file = settings.paths.secrets / "account.json"
        self._transport = transport  # tests inject a fake cloud
        self.state = AccountState()
        self.login_state = ""

    # ------------------------------------------------------------------ token storage
    def token(self) -> str | None:
        try:
            return json.loads(self.file.read_text(encoding="utf-8")).get("token") or None
        except (OSError, ValueError):
            return None

    def _save(self, token: str) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_text(json.dumps({"token": token}), encoding="utf-8")

    def clear(self) -> None:
        self.file.unlink(missing_ok=True)

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=self.cfg.check_timeout_s, transport=self._transport)

    # ------------------------------------------------------------------ online check
    def check(self) -> AccountState:
        """Verify the stored token with the server (every start: always-online sign-in)."""
        token = self.token()
        if not token:
            self.state = AccountState("signed_out")
            return self.state
        try:
            with self._client() as c:
                r = c.get(f"{self.base}/api/me", headers={"Authorization": f"Bearer {token}"})
        except httpx.HTTPError as exc:
            log.warning("Account server unreachable: %s", exc)
            self.state = AccountState("offline", "Friday can't reach her account server. Check "
                                                 "your internet connection and try again.")
            return self.state
        if r.status_code in (401, 403):
            self.clear()
            self.state = AccountState("signed_out", "You were signed out. Please sign in again.")
            return self.state
        if r.status_code != 200:
            self.state = AccountState(
                "error", f"The account server answered {r.status_code}. Try again soon.")
            return self.state
        d = r.json()
        self.state = AccountState("signed_in", "", d["user"], d.get("profile", {}).get("answers", {}),
                                  d.get("environments", []))
        return self.state

    # ------------------------------------------------------------------ sign in / out
    def login_url(self, port: int) -> str:
        self.login_state = secrets.token_urlsafe(16)
        return f"{self.base}/api/device/authorize?" + urlencode({
            "redirect_uri": f"http://127.0.0.1:{port}/api/account/callback",
            "state": self.login_state, "device": socket.gethostname()[:60] or "Windows PC"})

    def complete_login(self, token: str, state: str) -> AccountState:
        if not self.login_state or not secrets.compare_digest(state, self.login_state):
            self.state = AccountState("error", "That sign-in didn't come from this Friday. Try again.")
            return self.state
        self.login_state = ""
        self._save(token)
        return self.check()

    def logout(self) -> None:
        token = self.token()
        if token:
            try:
                with self._client() as c:
                    c.post(f"{self.base}/api/device/logout", headers={"Authorization": f"Bearer {token}"})
            except httpx.HTTPError:
                pass  # signed out locally either way
        self.clear()
        self.state = AccountState("signed_out", "Signed out.")

    # ------------------------------------------------------------------ per-account data
    def account_settings(self) -> Settings:
        """Settings whose data folder (and calendar sign-in) belong to this account."""
        uid = self.state.user["id"]
        root = self.settings.paths.data / "accounts" / uid
        self._adopt_guest(root)
        root.mkdir(parents=True, exist_ok=True)
        self._adopt_legacy(root)
        paths = self.settings.paths.model_copy(update={"data_dir": root})
        cal = self.settings.calendar.model_copy(update={"token_file": root / "google_token.json"})
        name = self.profile_name()
        assistant = self.settings.assistant.model_copy(
            update={"user_name": name or self.settings.assistant.user_name})
        return self.settings.model_copy(update={"paths": paths, "calendar": cal, "assistant": assistant})

    def _adopt_guest(self, root: Path) -> None:
        """A guest on this PC became (or signed in to) a full account: the account server lists
        the merged guest ids, and the guest's local chats, memory and environments move over
        when the account has no data on this PC yet."""
        if root.exists() and any(root.iterdir()):
            return
        accounts = self.settings.paths.data / "accounts"
        for gid in self.state.user.get("absorbed") or []:
            src = accounts / str(gid)
            if gid and str(gid).isalnum() and src.is_dir():
                root.parent.mkdir(parents=True, exist_ok=True)
                if root.exists():
                    root.rmdir()
                shutil.move(str(src), str(root))
                log.info("Moved guest data %s into account %s", gid, self.state.user.get("id"))
                return

    def _adopt_legacy(self, root: Path) -> None:
        """Data from before accounts goes to the first account that signs in on this PC."""
        data = self.settings.paths.data
        marker = data / "accounts" / ".legacy-adopted"
        if marker.exists() or not (data / "friday.db").exists():
            return
        for item in LEGACY_ITEMS:
            src = data / item
            if src.exists() and not (root / item).exists():
                shutil.move(str(src), str(root / item))
        old_token = self.settings.paths.resolve(self.settings.calendar.token_file)
        if old_token.is_file() and not (root / "google_token.json").exists():
            shutil.move(str(old_token), str(root / "google_token.json"))
        marker.write_text(self.state.user.get("email", ""), encoding="utf-8")
        log.info("Moved this PC's existing Friday data into account %s", self.state.user.get("email"))

    # ------------------------------------------------------------------ profile -> Friday
    def profile_name(self) -> str:
        return str(self.state.profile.get("name") or self.state.user.get("name") or "").strip()

    def about_user(self) -> str:
        """Stable description of the user for the system prompt (from onboarding answers)."""
        a = self.state.profile
        if not a:
            return ""

        def val(k: str) -> str:
            v = a.get(k)
            return ", ".join(v) if isinstance(v, list) else str(v or "").strip()

        parts = []
        if val("role"):
            parts.append(f"works as {val('role')}" + (f" in {val('field')}" if val("field") else ""))
        if val("goals"):
            parts.append(f"wants help with: {val('goals')}")
        if val("focus"):
            parts.append(f"is working toward: {val('focus')}")
        if val("schedule"):
            parts.append(f"usually gets things done: {val('schedule')}")
        text = "About the user (from their Friday account): " + "; ".join(parts) + "." if parts else ""
        if val("style"):
            text += f" They prefer replies that are: {val('style')}; match that."
        if val("notes"):
            text += f" They asked you to remember: {val('notes')}"
        return text.strip()

    def proactive_level(self) -> str:
        """'often' | 'some' | 'off' from the onboarding answer."""
        v = str(self.state.profile.get("proactive", "")).lower()
        if "only when" in v:
            return "off"
        if "few times" in v:
            return "some"
        return "often"

    # ------------------------------------------------------------------ environments sync
    def _api(self, method: str, path: str, **kw: Any) -> Any:
        token = self.token()
        if not token:
            return None
        with self._client() as c:
            r = c.request(method, f"{self.base}/api{path}",
                          headers={"Authorization": f"Bearer {token}"}, **kw)
        if r.status_code >= 400:
            raise httpx.HTTPStatusError(r.text[:200], request=r.request, response=r)
        return r.json()

    def push_create(self, name: str) -> str | None:
        try:
            return self._api("POST", "/environments", json={"name": name})["id"]
        except (httpx.HTTPError, TypeError, KeyError) as exc:
            log.warning("Couldn't add environment %r to the account: %s", name, exc)
            return None

    def push_rename(self, cloud_id: str, name: str) -> None:
        try:
            self._api("PATCH", f"/environments/{cloud_id}", json={"name": name})
        except httpx.HTTPError as exc:
            log.warning("Couldn't rename environment on the account: %s", exc)

    def push_delete(self, cloud_id: str) -> None:
        try:
            self._api("DELETE", f"/environments/{cloud_id}")
        except httpx.HTTPError as exc:
            log.warning("Couldn't delete environment on the account: %s", exc)
