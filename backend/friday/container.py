"""Builds and owns Friday's long-lived components. Tests inject fake LLM / embedder here."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

from friday.brain.agent import Agent
from friday.brain.gate import LLMGate
from friday.brain.llm_client import LLM, Embedder, OllamaEmbedder, OllamaLLM
from friday.brain.models import ModelService
from friday.config import Settings
from friday.events import EventBus
from friday.imagegen.service import ImageService
from friday.imagegen.tools import register_image_tools
from friday.integrations.google_calendar.analyzer import WorkHours
from friday.integrations.google_calendar.auth import CalendarAuth
from friday.integrations.google_calendar.client import GoogleCalendarClient, google_service_factory
from friday.integrations.google_calendar.tools import CalendarTools, register_calendar_tools
from friday.memory.extractor import FactExtractor
from friday.memory.resolver import llm_resolver
from friday.memory.store import MemoryStore
from friday.orchestrator import Orchestrator
from friday.organizer.notifier import windows_toast
from friday.organizer.scheduler import ReminderScheduler
from friday.organizer.store import OrganizerStore
from friday.organizer.tools import register_organizer_tools
from friday.prefs import Prefs
from friday.reflection.engine import ReflectionEngine, start_scheduler
from friday.reflection.suggest import SuggestionEngine
from friday.tools.builtin_memory import register_memory_tools
from friday.tools.code import register_code_tools
from friday.tools.dev import register_dev_tools
from friday.tools.files import FileGuard, register_file_tools
from friday.tools.registry import ToolRegistry
from friday.tools.system import register_system_tools
from friday.tools.web import register_web_tools
from friday.workspace import WorkspaceService

log = logging.getLogger(__name__)


class CalendarService:
    """Owns the Google Calendar connection; tools appear only while connected."""

    def __init__(self, settings: Settings, tools: ToolRegistry, reflection: ReflectionEngine,
                 service_factory=None) -> None:
        cfg = settings.calendar
        self.enabled = cfg.enabled and "calendar" in settings.tools.enabled_groups
        self.auth = CalendarAuth(settings.paths.resolve(cfg.credentials_file),
                                 settings.paths.resolve(cfg.token_file))
        self.settings = settings
        self.tools = tools
        self.reflection = reflection
        self._injected = service_factory is not None  # tests: fake API, no token needed
        self._factory = service_factory or google_service_factory(self.auth)
        self.cal: CalendarTools | None = None
        self.last_error: str | None = None

    def status(self) -> dict[str, Any]:
        return {"enabled": self.enabled, **self.auth.status(), "connected": self.cal is not None,
                "error": self.last_error}

    def activate(self) -> bool:
        """Register calendar tools if a token exists (no network call here)."""
        if not self.enabled or self.cal is not None:
            return self.cal is not None
        if not self.auth.status()["authorized"] and not self._injected:
            return False
        cfg = self.settings.calendar
        try:
            import tzlocal
            tz_name = tzlocal.get_localzone_name()
        except Exception:
            tz_name = None
        client = GoogleCalendarClient(self._factory, cfg.calendar_id, tz_name)
        wh = WorkHours(cfg.work_start_hour, cfg.work_end_hour,
                       timedelta(minutes=cfg.min_break_minutes),
                       timedelta(minutes=cfg.focus_block_minutes))
        self.cal = CalendarTools(client, wh)
        register_calendar_tools(self.tools, self.cal)
        self.reflection.add_provider("calendar", self.cal.overview)
        log.info("Google Calendar tools enabled")
        return True

    async def connect(self) -> dict[str, Any]:
        self.last_error = None
        try:
            await asyncio.to_thread(self.auth.sign_in)
        except Exception as exc:
            self.last_error = str(exc)
            return self.status()
        self.activate()
        return self.status()

    def disconnect(self) -> dict[str, Any]:
        self.auth.sign_out()
        self.tools.remove_group("calendar")
        self.reflection.providers.pop("calendar", None)
        self.cal = None
        return self.status()


@dataclass
class Friday:
    settings: Settings
    bus: EventBus
    llm: LLM
    memory: MemoryStore
    tools: ToolRegistry
    gate: LLMGate
    agent: Agent
    orchestrator: Orchestrator
    reflection: ReflectionEngine
    organizer: OrganizerStore
    reminders: ReminderScheduler
    calendar: CalendarService
    workspace: WorkspaceService
    prefs: Prefs
    models: ModelService
    images: ImageService
    suggestions: SuggestionEngine
    _scheduler: Any = field(default=None, repr=False)

    @classmethod
    def build(cls, settings: Settings, bus: EventBus, *, llm: LLM | None = None,
              embedder: Embedder | None = None, notifier=None,
              calendar_service_factory=None) -> Friday:
        llm = llm or OllamaLLM(settings)
        prefs = Prefs(settings.paths.data / "prefs.json")
        models = ModelService(settings, llm, bus, prefs)  # applies the remembered model
        embedder = embedder or OllamaEmbedder(settings)
        memory = MemoryStore(settings.paths.data, embedder, settings.memory.sqlite_file,
                             settings.memory.chroma_dir, resolver=llm_resolver(llm))
        groups = set(settings.tools.enabled_groups)
        tools = ToolRegistry(settings.tools.require_confirmation)
        register_memory_tools(tools, memory)
        if settings.tools.web_search.get("enabled", True):
            register_web_tools(tools, settings.tools.web_search)

        organizer = OrganizerStore(memory.engine)
        if notifier is None and settings.tools.notifications.get("windows_toast", True):
            notifier = windows_toast
        reminders = ReminderScheduler(organizer, bus, notifier)
        if "tasks" in groups:
            register_organizer_tools(tools, organizer, reminders)
        # Files are fenced to the active environment's trusted paths; anything else asks first.
        workspace = WorkspaceService(memory.engine, bus, settings.tools.files.get("roots") or [])
        guard = FileGuard(workspace.roots, on_trust=workspace.trust)
        if "files" in groups:
            register_file_tools(tools, guard=guard)
        if "system" in groups:
            register_system_tools(tools, guard)
        if "code" in groups:
            cfg = settings.tools.code_exec
            register_code_tools(tools, settings.paths.resolve(Path(cfg.get("workdir", "data/sandbox"))),
                                float(cfg.get("timeout_s", 20)))

        if "dev" in groups:  # coding mode: projects inside trusted folders
            dev_cfg = settings.tools.dev
            register_dev_tools(tools, guard, bus, settings.paths.data / "dev_backups",
                               float(dev_cfg.get("timeout_s", 600)), llm=llm)

        images = ImageService(settings, bus, llm)
        if "image" in groups and images.ready:  # appears once the models are downloaded
            register_image_tools(tools, images)

        gate = LLMGate()
        agent = Agent(settings, llm, memory, tools)
        agent.context_providers.append(workspace.prompt_note)
        agent.router.workspace_terms = lambda: workspace.terms() if workspace.roots() else []
        orch = Orchestrator(settings, bus, agent, memory, FactExtractor(llm, memory), gate,
                            workspace=workspace)
        reflection = ReflectionEngine(llm, memory, gate, bus)
        reflection.add_provider("tasks", lambda: _organizer_overview(organizer))
        suggestions = SuggestionEngine(llm, memory, gate, bus, reflection,
                                       settings.reflection.suggestions)
        calendar = CalendarService(settings, tools, reflection, calendar_service_factory)
        calendar.activate()
        return cls(settings, bus, llm, memory, tools, gate, agent, orch, reflection,
                   organizer, reminders, calendar, workspace, prefs, models, images, suggestions)

    def start_background(self) -> None:
        self.reminders.start()
        cfg = self.settings.reflection
        if cfg.enabled:
            self._scheduler = start_scheduler(self.reflection, cfg.interval_minutes,
                                              cfg.daily_briefing_time)
            log.info("Reflection every %d min, briefing at %s", cfg.interval_minutes,
                     cfg.daily_briefing_time)
            minutes = self.suggestions.interval_minutes
            if minutes:  # Friday's own suggestions (first a few minutes after start)
                from datetime import datetime, timedelta
                self._scheduler.add_job(self.suggestions.scheduled, "interval", minutes=minutes,
                                        id="suggest", coalesce=True, max_instances=1,
                                        next_run_time=datetime.now() + timedelta(minutes=3))
                log.info("Suggestions every %d min (%s)", minutes, self.suggestions.level)

    async def shutdown(self) -> None:
        if self._scheduler:
            self._scheduler.shutdown(wait=False)
        await self.reminders.stop()
        await self.orchestrator.shutdown()


async def _organizer_overview(store: OrganizerStore) -> str:
    from datetime import UTC, datetime

    from friday.tools.timeparse import fmt

    tasks = await store.list_tasks(limit=30)
    rem = await store.pending_reminders(limit=10)
    now = datetime.now(UTC)
    lines = [f"Open to-dos: {len(tasks)}"]
    for t in tasks[:15]:
        due = ""
        if t.due_at:
            due = f" (due {fmt(t.due_at.astimezone())}{', OVERDUE' if t.due_at < now else ''})"
        lines.append(f"- {t.title}{due}")
    if rem:
        lines.append("Upcoming reminders: " + "; ".join(
            f"{r.text} at {fmt(r.due_at.astimezone())}" for r in rem))
    return "\n".join(lines)
