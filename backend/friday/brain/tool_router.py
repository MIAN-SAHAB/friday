"""Choose which tool groups the LLM sees this turn.

Why: every tool schema is prompt text. With all Phase 4 tools (~2,500 tokens) and a GTX 1660
Super that reads prompts at ~210 tok/s, each prompt-cache miss would cost ~10 s. So only
`core` is always sent; other groups are added when the request mentions their domain and stay
active for a few turns ("sticky") so follow-ups like "move it to 4pm" keep working.

The set is ordered and stable, so consecutive turns in the same domain share a cached prefix.
"""

from __future__ import annotations

import re
from collections.abc import Callable

GROUP_KEYWORDS: dict[str, re.Pattern[str]] = {
    # Coding mode: building or changing software in a project folder.
    "dev": re.compile(
        r"\b((build|create|make|scaffold|set ?up|start|develop|code|implement|generate)\b.{0,40}"
        r"\b(website|web ?site|web ?app|app|application|project|landing page|page|component|"
        r"portfolio|dashboard|frontend|backend|api|site)|next\.?js|react|tailwind|gsap|"
        r"typescript|npm|npx|node_modules|package\.json|vite|\.tsx|\.jsx|"
        r"npm run|build error|compile error|fix (the|this|that) (bug|error|build))\b", re.I),
    "image": re.compile(
        r"\b((draw|paint|sketch) (me|us|a|an|the|my|some)\b|"
        r"illustrat\w*|render|generate (an? |the )?(image|picture|photo)|"
        r"(make|create) (me )?(an? |the )?(image|picture|photo|drawing|painting|wallpaper|logo|poster)|"
        r"image of|picture of|wallpaper|artwork)\b", re.I),
    "calendar": re.compile(
        r"\b(calendar|schedule[ds]?|agenda|meetings?|events?|appointments?|book(ed|ing)?|"
        r"busy|free (time|slot)|availability|reschedule|move (it|the|my)|cancel (it|the|my)|"
        r"focus (time|block)|back-to-back|day look|week look|planner|"
        r"what (do i have|have i got|'?s planned)|am i free)\b", re.I),
    "tasks": re.compile(
        r"\b(remind(er|ers)?|remind me|timer|alarm|countdown|in \d+ (min|minute|hour)s?|"
        r"to-?do|tasks?|checklist|done with|mark .* (done|complete)|complete[d]?|"
        r"notes?|jot|write (this|that) down|shopping list|list)\b", re.I),
    "files": re.compile(
        r"\b(files?|folders?|director(y|ies)|documents?|downloads?|desktop|pdf|txt|docx?|"
        r"csv|xlsx?|rename|move .* to|delete .* file|find .* file|read (the|my|this) file|"
        r"open (the|my) .*(file|folder))\b", re.I),
    "system": re.compile(
        r"\b(open|launch|start|run (the )?app|close the app|clipboard|copy (this|that)|paste|"
        r"play|song|music|youtube|video|games?|steam|"
        r"cpu|ram|memory usage|gpu|vram|disk|storage|battery|uptime|system (stats|info)|"
        r"computer|pc|volume|website)\b", re.I),
    "code": re.compile(
        r"\b(run (this|the|some|a) (code|script|command)|execute|python|powershell|"
        r"shell|terminal|script|calculate .*(precisely|exactly)|compute)\b", re.I),
}

# A reference to the project the user trusted (only used when the environment has folders).
PROJECT_REF = re.compile(
    r"\b((this|the|my|our|that|its|it's) (app|application|project|code|codebase|repo|"
    r"repository|website|site|web ?app|source( code)?|folder|program|software|stack|"
    r"files)|tech ?stack|codebase|source code|built (with|in|on)|written in|"
    r"what does (it|this) do|(read|understand|analy[sz]e|summari[sz]e|explain|review|"
    r"explore|scan|inspect|audit|go through|look (at|into|through)) (it|this|that|the|"
    r"my|everything|all)\b)", re.I)

CHANGE_VERB = re.compile(
    r"\b(add|change|edit|fix|update|make|build|create|implement|remove|rename|refactor|replace|"
    r"install|run|style|restyle|animate|redesign|improve)\b", re.I)

ALWAYS = ("core",)
STICKY_TURNS = 3  # the matching turn + two follow-ups

# The assistant is called Friday: "Hey Friday," / "thanks Friday" must not look like the weekday.
VOCATIVE = re.compile(r"(^\W*(hey|hi|hello|ok(ay)?|yo)?\W*friday\b\W*|"
                      r"\b(thanks|thank you|cheers|bye|okay|ok|hey|hi)\W+friday\b)", re.I)


def strip_name(text: str) -> str:
    return VOCATIVE.sub(" ", text)


class ToolRouter:
    def __init__(self) -> None:
        self._prev: set[str] = set()
        self._follow_ups = 0
        self.last_hits: set[str] = set()  # groups matched by THIS message
        # Names of the active environment and its trusted folders ("Answer Wellness", ...).
        # When set, project-style requests about them also bring in the file tools.
        self.workspace_terms: Callable[[], list[str]] | None = None

    def select(self, text: str, available: set[str]) -> set[str]:
        """A message that names a domain gets exactly core + that domain (groups don't pile
        up across turns: more tools = more prompt tokens = slower and less reliable). A message
        that names none ("make it 4pm") keeps the previous turn's groups for up to
        STICKY_TURNS - 1 follow-ups."""
        text = strip_name(text)
        hits = {g for g, rx in GROUP_KEYWORDS.items() if g in available and rx.search(text)}
        about = self._about_workspace(text)
        if "files" in available and "files" not in hits and about:
            hits.add("files")
        if "dev" in available and "dev" not in hits and about and CHANGE_VERB.search(text):
            hits.add("dev")  # "add a footer to the site", "fix the trixsol header"
        self.last_hits = hits
        core = set(ALWAYS) & available
        if hits:
            self._prev, self._follow_ups = hits, 0
            return core | hits
        self._follow_ups += 1
        if self._prev and self._follow_ups < STICKY_TURNS:
            return core | (self._prev & available)
        self._prev = set()
        return core

    def _about_workspace(self, text: str) -> bool:
        """True if the message is about the trusted project itself ("read and understand this
        app", "what's its tech stack", "explain the Answer Wellness code")."""
        if self.workspace_terms is None:
            return False
        terms = [t for t in self.workspace_terms() if len(t) >= 3]
        if not terms:
            return False
        low = " ".join(text.lower().replace("-", " ").replace("_", " ").split())
        return bool(PROJECT_REF.search(text)) or any(t in low for t in terms)

    def reset(self) -> None:
        """A different conversation: earlier follow-up context no longer applies."""
        self._prev, self._follow_ups, self.last_hits = set(), 0, set()
