"""LLM tools for reminders, timers, to-dos and notes (tool group "tasks")."""

from __future__ import annotations

from datetime import UTC, datetime

from friday.organizer.scheduler import ReminderScheduler
from friday.organizer.store import REPEATS, OrganizerStore
from friday.tools.registry import ToolRegistry, build_tool
from friday.tools.timeparse import fmt, now, parse_duration, parse_when

GROUP = "tasks"


def _until(dt: datetime) -> str:
    secs = (dt - datetime.now(UTC)).total_seconds()
    if secs < 90:
        return f"in {max(1, round(secs))} seconds"
    if secs < 5400:
        return f"in {round(secs / 60)} minutes"
    if secs < 172800:
        return f"in {secs / 3600:.1f} hours"
    return f"in {round(secs / 86400)} days"


def register_organizer_tools(registry: ToolRegistry, store: OrganizerStore,
                             scheduler: ReminderScheduler) -> None:
    # ------------------------------------------------------------- reminders & timers
    async def timer_remind(text: str, when: str, repeat: str = "") -> str:
        """Set a reminder that alerts the user at a time.

        text: what to remind about, e.g. "call mom"
        when: natural time as the user said it, e.g. "at 6pm", "tomorrow 9am", "in 20 minutes"
        repeat: optional: daily, weekdays or weekly
        """
        due = parse_when(when)
        if due is None:
            return f"Couldn't understand the time '{when}'. Ask the user for a clearer time."
        if due <= now():
            return f"'{when}' resolves to {fmt(due)}, which is in the past. Ask for a future time."
        rep = repeat.lower().strip() if repeat and repeat.lower().strip() in REPEATS else None
        r = await store.add_reminder(text, due, "reminder", rep)
        scheduler.poke()
        return (f"Reminder #{r.id} set for {fmt(due)} ({_until(r.due_at)})"
                + (f", repeating {rep}" if rep else "") + f": {text}")

    async def timer_start(duration: str, label: str = "Timer") -> str:
        """Start a countdown timer.

        duration: e.g. "10 minutes", "1 hour 30 min", "90 seconds"
        label: optional name, e.g. "pasta"
        """
        delta = parse_duration(duration, default_minutes=0)
        if delta.total_seconds() < 1:
            return f"Couldn't understand the duration '{duration}'."
        r = await store.add_reminder(label or "Timer", now() + delta, "timer")
        scheduler.poke()
        return f"Timer #{r.id} '{label}' started: rings at {fmt(r.due_at.astimezone())} ({_until(r.due_at)})."

    async def timer_list() -> str:
        """List upcoming reminders and running timers."""
        items = await store.pending_reminders(limit=20)
        if not items:
            return "No reminders or timers pending."
        return "\n".join(
            f"#{r.id} {r.kind}: {r.text} at {fmt(r.due_at.astimezone())} ({_until(r.due_at)})"
            + (f", repeats {r.repeat}" if r.repeat else "") for r in items)

    async def timer_cancel(reminder_id: int) -> str:
        """Cancel a pending reminder or timer by its id (see timer_list).

        reminder_id: the number shown by timer_list
        """
        r = await store.cancel_reminder(int(reminder_id))
        scheduler.poke()
        return f"Cancelled #{reminder_id}: {r.text}." if r else f"No pending reminder #{reminder_id}."

    # ------------------------------------------------------------- tasks
    async def task_add(title: str, due: str = "", priority: str = "normal") -> str:
        """Add an item to the user's to-do list.

        title: the task, e.g. "renew passport"
        due: optional natural deadline, e.g. "Friday", "tomorrow 5pm"
        priority: low, normal or high
        """
        due_dt = parse_when(due) if due else None
        if due and due_dt is None:
            return f"Couldn't understand the due date '{due}'. Ask the user, or add it without one."
        t = await store.add_task(title, due_dt, priority.lower())
        return f"Added task #{t.id}: {t.title}" + (f" (due {fmt(due_dt)})" if due_dt else "") \
            + (f" [{t.priority}]" if t.priority != "normal" else "")

    async def task_list(include_done: bool = False) -> str:
        """Show the user's to-do list (open tasks; overdue ones are flagged)."""
        tasks = await store.list_tasks(include_done=include_done, limit=30)
        if not tasks:
            return "The to-do list is empty."
        out = []
        for t in tasks:
            line = f"#{t.id} {'[done] ' if t.done else ''}{t.title}"
            if t.due_at:
                overdue = not t.done and t.due_at < datetime.now(UTC)
                line += f" (due {fmt(t.due_at.astimezone())}{', OVERDUE' if overdue else ''})"
            if t.priority == "high":
                line += " [high]"
            out.append(line)
        return "\n".join(out)

    async def task_complete(task: str) -> str:
        """Mark a to-do as done.

        task: the task id (e.g. "3") or words from its title (e.g. "passport")
        """
        matches = [t for t in await store.find_task(task) if not t.done]
        if not matches:
            return f"No open task matches '{task}'."
        if len(matches) > 1:
            return "Several tasks match; ask which one: " + "; ".join(
                f"#{t.id} {t.title}" for t in matches[:5])
        t = await store.set_task_done(matches[0].id)
        return f"Done: #{t.id} {t.title}."

    async def task_delete(task_id: int) -> str:
        """Delete a to-do permanently (use task_complete for finished tasks).

        task_id: the task id from task_list
        """
        ok = await store.delete_task(int(task_id))
        return f"Deleted task #{task_id}." if ok else f"No task #{task_id}."

    async def task_delete_summary(args: dict) -> str:
        found = await store.find_task(args.get("task_id", ""))
        return f"Delete to-do: “{found[0].title}”" if found else f"Delete to-do #{args.get('task_id')}"

    # ------------------------------------------------------------- notes
    async def note_add(text: str, title: str = "") -> str:
        """Save a note for the user (longer text they may want to look up later).

        text: the note content
        title: optional short title
        """
        n = await store.add_note(text, title)
        return f"Saved note #{n.id}: {n.title}"

    async def note_search(query: str = "") -> str:
        """Find the user's notes by words (empty query lists the latest notes).

        query: words to look for
        """
        notes = await store.search_notes(query, limit=6)
        if not notes:
            return "No matching notes."
        return "\n\n".join(f"#{n.id} {n.title} ({n.created_at.astimezone():%d %b})\n{n.body[:500]}"
                           for n in notes)

    async def note_delete(note_id: int) -> str:
        """Delete a note permanently.

        note_id: the note id from note_search
        """
        n = await store.delete_note(int(note_id))
        return f"Deleted note #{note_id}." if n else f"No note #{note_id}."

    t = lambda fn, **kw: build_tool(fn, group=GROUP, **kw)  # noqa: E731
    registry.add(
        t(timer_remind), t(timer_start), t(timer_list), t(timer_cancel),
        t(task_add), t(task_list), t(task_complete),
        t(task_delete, sensitive=True, summary=task_delete_summary),
        t(note_add), t(note_search),
        t(note_delete, sensitive=True, summary=lambda a: f"Delete note #{a.get('note_id')}"),
    )
