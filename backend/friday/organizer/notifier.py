"""Native Windows toast notifications without extra packages.

Uses the WinRT ToastNotificationManager through Windows PowerShell (built into Windows 10/11),
registered under PowerShell's AppUserModelID so no app registration is needed. Failures are
logged and ignored: the HUD toast still shows, and from Phase 3 Friday also speaks it.
"""

from __future__ import annotations

import asyncio
import logging
import subprocess
import sys
from xml.sax.saxutils import escape

log = logging.getLogger(__name__)

APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"

SCRIPT = """
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml([Console]::In.ReadToEnd())
$toast = New-Object Windows.UI.Notifications.ToastNotification $xml
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{app}').Show($toast)
"""


def toast_xml(title: str, body: str) -> str:
    return ('<toast scenario="reminder"><visual><binding template="ToastGeneric">'
            f"<text>{escape(title)}</text><text>{escape(body)}</text>"
            "</binding></visual>"
            '<actions><action content="Dismiss" arguments="dismiss" activationType="system"/>'
            '</actions><audio src="ms-winsoundevent:Notification.Reminder"/></toast>')


async def windows_toast(title: str, body: str) -> bool:
    if sys.platform != "win32":
        return False
    try:
        # XML goes via stdin, so reminder text can never be interpreted as PowerShell code.
        proc = await asyncio.create_subprocess_exec(
            "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
            SCRIPT.replace("{app}", APP_ID),
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        _, err = await asyncio.wait_for(proc.communicate(toast_xml(title, body).encode()), 15)
        if proc.returncode != 0:
            log.warning("Toast failed: %s", err.decode(errors="replace")[:300])
            return False
        return True
    except Exception as exc:
        log.warning("Toast failed: %s", exc)
        return False
