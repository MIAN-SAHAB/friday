"""Code execution (group "code"). Every run needs the user's approval in the HUD, which shows
the exact code. Honest scope: this is confirm + time limit + scratch working folder, NOT an
OS-level sandbox; approved code runs with your user's permissions.
"""

from __future__ import annotations

import asyncio
import contextlib
import subprocess
import sys
from pathlib import Path

import psutil

from friday.tools.registry import ToolRegistry, build_tool

GROUP = "code"
MAX_OUTPUT = 4000


async def _run(argv: list[str], cwd: Path, timeout_s: float, stdin: bytes | None = None) -> str:
    cwd.mkdir(parents=True, exist_ok=True)
    proc = await asyncio.create_subprocess_exec(
        *argv, cwd=str(cwd), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        out, _ = await asyncio.wait_for(proc.communicate(stdin), timeout_s)
    except TimeoutError:
        with contextlib.suppress(psutil.Error):  # kill the whole tree (child processes too)
            parent = psutil.Process(proc.pid)
            for child in parent.children(recursive=True):
                child.kill()
            parent.kill()
        with contextlib.suppress(Exception):  # reap it so its pipes/transports get closed
            await asyncio.wait_for(proc.communicate(), 5)
        return f"Stopped after {timeout_s:.0f} s (time limit)."
    text = out.decode("utf-8", errors="replace").strip()
    if len(text) > MAX_OUTPUT:
        text = text[:MAX_OUTPUT] + f"\n[...{len(text) - MAX_OUTPUT} more characters]"
    status = "ok" if proc.returncode == 0 else f"exit code {proc.returncode}"
    return f"[{status}]\n{text or '(no output)'}"


def register_code_tools(registry: ToolRegistry, workdir: Path, timeout_s: float = 20) -> None:
    async def code_run_python(code: str) -> str:
        """Run a short Python script and return its printed output. Use print() for results.
        Good for exact maths, data wrangling or quick checks.

        code: complete Python source
        """
        # -I: isolated mode (ignores PYTHON* env vars, user site-packages and the cwd on sys.path)
        return await _run([sys.executable, "-I", "-X", "utf8", "-"], workdir, timeout_s,
                          code.encode("utf-8"))

    async def code_run_shell(command: str) -> str:
        """Run a PowerShell command and return its output.

        command: the PowerShell command line
        """
        return await _run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                          workdir, timeout_s)

    def show(label: str, key: str):
        return lambda a: f"{label}:\n{str(a.get(key, ''))[:1500]}"

    registry.add(
        build_tool(code_run_python, group=GROUP, sensitive=True, summary=show("Run Python", "code")),
        build_tool(code_run_shell, group=GROUP, sensitive=True, summary=show("Run PowerShell", "command")),
    )
