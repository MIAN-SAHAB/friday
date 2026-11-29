"""Transactional email over Gmail SMTP (STARTTLS, port 587, App Password).

Without SMTP settings (local development) the message is logged instead of sent, so sign-up
can still be tested: the verification link appears in the server log.
"""

from __future__ import annotations

import html
import logging
import smtplib
import ssl
from email.message import EmailMessage

from friday_cloud.config import config

log = logging.getLogger("friday_cloud.mail")
outbox: list[EmailMessage] = []  # last messages in dev mode (tests read it)


def _wrap(title: str, body_html: str, button: str, url: str) -> str:
    return f"""<!doctype html><html><body style="margin:0;background:#0d0b12;font-family:Segoe UI,Arial,sans-serif">
<table width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:40px 16px">
<table width="520" cellpadding="0" cellspacing="0" style="background:#16131d;border:1px solid #2c2638;border-radius:16px">
<tr><td style="padding:36px 36px 8px;color:#a78bfa;font-size:24px;font-weight:600">Friday</td></tr>
<tr><td style="padding:8px 36px;color:#ede9f3;font-size:20px;font-weight:600">{html.escape(title)}</td></tr>
<tr><td style="padding:8px 36px 24px;color:#b8b1c6;font-size:15px;line-height:1.6">{body_html}</td></tr>
<tr><td style="padding:0 36px 32px"><a href="{html.escape(url)}" style="display:inline-block;background:#a78bfa;
color:#0d0b12;text-decoration:none;font-weight:600;padding:12px 22px;border-radius:999px">{html.escape(button)}</a></td></tr>
<tr><td style="padding:0 36px 32px;color:#8f87a0;font-size:12px;line-height:1.5">If the button doesn't work, open this link:<br>
<span style="color:#c4b5fd;word-break:break-all">{html.escape(url)}</span></td></tr>
</table></td></tr></table></body></html>"""


def send(to: str, subject: str, title: str, body_html: str, button: str, url: str, text: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = config.smtp_from
    msg["To"] = to
    msg.set_content(f"{text}\n\n{url}\n")
    msg.add_alternative(_wrap(title, body_html, button, url), subtype="html")
    if not config.email_enabled:
        outbox.append(msg)
        del outbox[:-20]
        log.warning("SMTP not configured; email to %s not sent. Link: %s", to, url)
        return
    with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as s:
        s.starttls(context=ssl.create_default_context())
        s.login(config.smtp_user, config.smtp_password)
        s.send_message(msg)


def send_verification(to: str, name: str, url: str) -> None:
    hi = f"Hi {html.escape(name)}," if name else "Hi,"
    send(to, "Confirm your email for Friday", "Confirm your email",
         f"{hi}<br><br>Welcome to Friday! Please confirm this is your email address to activate "
         "your account. The link is valid for 24 hours.",
         "Confirm email", url,
         "Welcome to Friday! Confirm your email address to activate your account (valid 24 hours):")


def send_reset(to: str, url: str) -> None:
    send(to, "Reset your Friday password", "Reset your password",
         "Someone (hopefully you) asked to reset the password for this Friday account. "
         "The link is valid for 1 hour. If it wasn't you, ignore this email.",
         "Choose a new password", url,
         "Reset your Friday password (valid 1 hour):")
