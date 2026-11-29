"""Tool registry: turns plain Python functions into LLM tools.

    @tool(sensitive=True)
    async def delete_file(path: str) -> str:
        '''Delete a file from disk.

        path: absolute path of the file to delete
        '''

- JSON schema is generated from type hints (str/int/float/bool/list[str], Optional, defaults).
- The first docstring paragraph becomes the tool description; `name: text` lines describe params.
- `sensitive=True` (or listing the name in config `tools.require_confirmation`) means the call
  pauses until the user approves it by voice or in the HUD.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import re
import types
import typing
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

log = logging.getLogger(__name__)

# (tool name, arguments, human summary) -> approved?
ConfirmFn = Callable[[str, dict[str, Any], str], Awaitable[bool]]

_JSON_TYPES: dict[Any, str] = {str: "string", int: "integer", float: "number", bool: "boolean"}


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    fn: Callable[..., Any]
    sensitive: bool = False
    group: str = "core"  # tool group; the per-turn router decides which groups the LLM sees
    # Per-call confirmation rule (e.g. web_fetch of a URL the user never mentioned).
    confirm_if: Callable[[dict[str, Any]], bool] | None = None
    # Human-readable description shown in the confirmation prompt; may be async.
    summary: Callable[[dict[str, Any]], str | Awaitable[str]] | None = None

    def schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    def describe_call(self, args: dict[str, Any]) -> str | Awaitable[str]:
        if self.summary:
            return self.summary(args)
        shown = ", ".join(f"{k}={v!r}" for k, v in args.items())
        return f"{self.name}({shown})"


def _json_type(annotation: Any) -> dict[str, Any]:
    origin = typing.get_origin(annotation)
    if origin in (typing.Union, types.UnionType):
        inner = [a for a in typing.get_args(annotation) if a is not type(None)]
        return _json_type(inner[0]) if inner else {"type": "string"}
    if origin in (list, tuple, set):
        (item,) = typing.get_args(annotation)[:1] or (str,)
        return {"type": "array", "items": _json_type(item)}
    if origin is typing.Literal:
        vals = list(typing.get_args(annotation))
        return {"type": _JSON_TYPES.get(type(vals[0]), "string"), "enum": vals}
    return {"type": _JSON_TYPES.get(annotation, "string")}


def _parse_doc(doc: str) -> tuple[str, dict[str, str]]:
    doc = inspect.cleandoc(doc or "")
    paragraphs = doc.split("\n\n")
    description = " ".join(paragraphs[0].split()) if paragraphs else ""
    params: dict[str, str] = {}
    for line in doc.splitlines()[1:]:
        name, sep, text = line.strip().partition(":")
        if sep and name.isidentifier():
            params[name] = text.strip()
    return description, params


def build_tool(
    fn: Callable[..., Any],
    *,
    name: str | None = None,
    sensitive: bool = False,
    summary: Callable[[dict[str, Any]], Any] | None = None,
    group: str = "core",
    confirm_if: Callable[[dict[str, Any]], bool] | None = None,
) -> Tool:
    description, param_docs = _parse_doc(fn.__doc__ or "")
    hints = typing.get_type_hints(fn)
    props: dict[str, Any] = {}
    required: list[str] = []
    for pname, p in inspect.signature(fn).parameters.items():
        if pname.startswith("_") or p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        schema = _json_type(hints.get(pname, str))
        if pname in param_docs:
            schema["description"] = param_docs[pname]
        props[pname] = schema
        if p.default is inspect.Parameter.empty:
            required.append(pname)
    return Tool(
        name=name or fn.__name__,
        description=description or (name or fn.__name__),
        parameters={"type": "object", "properties": props, "required": required},
        fn=fn,
        sensitive=sensitive,
        summary=summary,
        group=group,
        confirm_if=confirm_if,
    )


def tool(
    _fn: Callable[..., Any] | None = None,
    *,
    name: str | None = None,
    sensitive: bool = False,
    summary: Callable[[dict[str, Any]], Any] | None = None,
    group: str = "core",
):
    """Decorator: marks a function as a tool. Register it with `ToolRegistry.add`."""

    def wrap(fn: Callable[..., Any]) -> Callable[..., Any]:
        fn.__friday_tool__ = build_tool(fn, name=name, sensitive=sensitive,  # type: ignore[attr-defined]
                                        summary=summary, group=group)
        return fn

    return wrap(_fn) if _fn else wrap


CONTROL_TOKENS = re.compile(r"\s*/(?:no_)?think\b\s*$|<\|[a-z_]+\|>|</?think>", re.I)


def clean_arg(v: Any) -> Any:
    if isinstance(v, str):
        return CONTROL_TOKENS.sub("", v).rstrip() if CONTROL_TOKENS.search(v) else v
    if isinstance(v, list):
        return [clean_arg(x) for x in v]
    if isinstance(v, dict):
        return {k: clean_arg(x) for k, x in v.items()}
    return v


def _squash(name: str) -> str:
    return re.sub(r"[^a-z]", "", name.lower())


def align_args(params: dict[str, Any], args: dict[str, Any]) -> dict[str, Any]:
    """Map near-miss argument names onto the real ones ("filePath"/"file_path" -> "path",
    "cmd" -> "command"). Small models often guess a parameter name from other APIs."""
    props = params.get("properties", {})
    out = {k: v for k, v in args.items() if k in props}
    missing = [p for p in props if p not in out]
    required = [p for p in params.get("required", []) if p not in out]
    extra = {k: v for k, v in args.items() if k not in props}
    for k, v in extra.items():
        sk = _squash(k)
        match = next((p for p in missing if len(_squash(p)) >= 3
                      and (_squash(p) == sk or _squash(p) in sk or sk in _squash(p))), None)
        if match is None and len(required) == 1 and len(extra) == 1:
            match = required[0]  # the one required slot still empty
        if match:
            out[match] = v
            missing.remove(match)
            if match in required:
                required.remove(match)
    return out


class NeedsApproval(Exception):  # noqa: N818 - it's a request, not an error
    """Raised by a tool that can continue only with the user's OK (e.g. "trust this folder?").

    The registry asks through the same confirmation channel as sensitive tools (HUD dialog or a
    spoken yes/no), runs `approve()` if granted, then runs the tool once more.
    """

    def __init__(self, kind: str, summary: str, args: dict[str, Any],
                 approve: Callable[[], Any], refusal: str) -> None:
        super().__init__(summary)
        self.kind, self.summary, self.params = kind, summary, args  # not .args (Exception)
        self.approve, self.refusal = approve, refusal


@dataclass
class ToolResult:
    name: str
    ok: bool
    output: str
    denied: bool = False


class ToolRegistry:
    def __init__(self, require_confirmation: list[str] | None = None) -> None:
        self._tools: dict[str, Tool] = {}
        self._force_confirm = set(require_confirmation or [])
        self._observers: list[Callable[[str], None]] = []

    def on_user_text(self, fn: Callable[[str], None]) -> None:
        """Register a callback that sees each user message (before any tool runs)."""
        self._observers.append(fn)

    def observe_user_text(self, text: str) -> None:
        for fn in self._observers:
            fn(text)

    def add(self, *items: Callable[..., Any] | Tool) -> None:
        for item in items:
            t = item if isinstance(item, Tool) else getattr(item, "__friday_tool__", None)
            if t is None:
                t = build_tool(item)  # plain function: register with defaults
            if t.name in self._tools:
                raise ValueError(f"Duplicate tool name: {t.name}")
            self._tools[t.name] = t

    def add_module(self, module: Any) -> None:
        """Register every @tool-decorated function in a module."""
        for obj in vars(module).values():
            if callable(obj) and hasattr(obj, "__friday_tool__"):
                self.add(obj)

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def schemas(self, groups: set[str] | None = None) -> list[dict[str, Any]]:
        """Schemas for the LLM; `groups=None` means all. Order is stable (registration order)
        so identical group sets produce identical prompt prefixes (KV-cache friendly)."""
        return [t.schema() for t in self._tools.values() if groups is None or t.group in groups]

    def groups(self) -> set[str]:
        return {t.group for t in self._tools.values()}

    def remove_group(self, group: str) -> None:
        self._tools = {n: t for n, t in self._tools.items() if t.group != group}

    def needs_confirmation(self, name: str, args: dict[str, Any] | None = None) -> bool:
        t = self._tools.get(name)
        if t is None:
            return False
        if t.sensitive or name in self._force_confirm:
            return True
        return bool(t.confirm_if and t.confirm_if(args or {}))

    async def execute(
        self, name: str, args: dict[str, Any], confirm: ConfirmFn | None = None
    ) -> ToolResult:
        t = self._tools.get(name)
        if t is None:
            return ToolResult(name, False, f"Unknown tool '{name}'. Available: {self.names()}")

        if self.needs_confirmation(name, args):
            summary = t.describe_call(args)
            if inspect.isawaitable(summary):  # summaries may look things up (e.g. fact text)
                summary = await summary
            approved = await confirm(name, args, summary) if confirm else False
            if not approved:
                return ToolResult(name, False, "The user declined this action.", denied=True)

        # Small models sometimes append chat-template control tokens ("/no_think") to
        # arguments; one ended up inside a shell command. Strip them from every string.
        known = {k: clean_arg(v) for k, v in align_args(t.parameters, args).items()
                 if k in t.parameters["properties"]}
        missing = [r for r in t.parameters.get("required", []) if r not in known]
        if missing:
            want = ", ".join(t.parameters["properties"])
            return ToolResult(name, False, f"Missing {', '.join(missing)}. {name} takes: {want}. "
                                           "Call it again with those argument names.")
        asked: set[str] = set()
        try:
            while True:
                try:
                    out = t.fn(**known)
                    if inspect.isawaitable(out):
                        out = await out
                    break
                except NeedsApproval as req:
                    if confirm is None or req.summary in asked:
                        return ToolResult(name, False, req.refusal, denied=True)
                    asked.add(req.summary)
                    if not await confirm(req.kind, req.params, req.summary):
                        return ToolResult(name, False, req.refusal, denied=True)
                    granted = req.approve()
                    if inspect.isawaitable(granted):
                        await granted
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.exception("Tool %s failed", name)
            return ToolResult(name, False, f"Error: {type(exc).__name__}: {exc}")
        if not isinstance(out, str):
            out = json.dumps(out, default=str, ensure_ascii=False)
        return ToolResult(name, True, out)
