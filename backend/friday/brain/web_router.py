"""Pre-routing for web tools.

Measured: qwen3-4B (non-thinking) often answers "I don't have access to real-time data" or
"I can't open links" instead of calling `web_search` / `web_fetch`. For requests that clearly
need the web, the agent runs the tool *before* the first LLM call and hands the model the
results, so it only has to read and answer. Everything else is left to the model's own
tool-calling.

Triggers are split in two: TOPIC words are enough on their own ("weather in Lahore"), while
TIME words ("today", "now") only count together with a topic ("how are you today" must not
search the web).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

URL = re.compile(r"https?://[^\s<>\"')\]]+", re.I)

TOPIC = re.compile(
    r"\b(news|headlines?|weather|forecast|temperature|rain|"
    r"prices?|cost of|stocks?|shares?|exchange rate|crypto|bitcoin|"
    r"scores?|won|wins?|winner|results?|standings|match|fixtures?|grand prix|election|"
    r"release[sd]?|version|update[sd]?|launch(ed)?|announce[sd]?|"
    r"latest|newest|most recent|"
    r"who is the (ceo|president|prime minister|owner|founder)|"
    r"search (for|the web|online)|look (it )?up|google it|on the (web|internet))\b",
    re.I,
)
EXPLICIT_SEARCH = re.compile(r"\b(search|look (it )?up|google|on the (web|internet)|online)\b", re.I)
# Recency cues: ask the search engines for recent pages only.
RECENT = re.compile(
    r"\b(latest|newest|most recent|recent(ly)?|current(ly)?|today|tonight|yesterday|"
    r"this (week|month)|right now|now|won|winner|news|headlines?|score)\b", re.I)
# Questions about the user's own things ("my schedule today") are memory/calendar territory.
# Only possessives count: "tell me the weather" is still a web question.
PERSONAL = re.compile(r"\b(my|mine|our)\b", re.I)
FILLER = re.compile(r"^(hey|hi|ok(ay)?|so|friday|please|can you|could you|would you|tell me|"
                    r"do you know|search( the web)?( for)?|look up|google)[,\s]+", re.I)


@dataclass
class WebRoute:
    tool: str            # "web_search" | "web_fetch"
    args: dict[str, str]


NEWS = re.compile(r"\b(news|headlines?|this week|what'?s happening|breaking)\b", re.I)


def is_recent(text: str) -> bool:
    return bool(RECENT.search(text))


def is_news(text: str) -> bool:
    """News questions go to news engines (dated articles) instead of general web search,
    which mostly returns news-site homepages with little readable text."""
    return bool(NEWS.search(text))


def route(text: str) -> WebRoute | None:
    if m := URL.search(text):
        url = m.group(0).rstrip(".,;:!?")
        focus = URL.sub("", text).strip(" :-")[:120]
        return WebRoute("web_fetch", {"url": url, "focus": focus})
    if not TOPIC.search(text):
        return None
    if PERSONAL.search(text) and not EXPLICIT_SEARCH.search(text):
        return None  # "what's on my schedule today" -> calendar/memory, not Google
    query = text.strip()
    for _ in range(4):  # peel polite prefixes: "Hey Friday, can you tell me ..."
        query = FILLER.sub("", query).strip()
    return WebRoute("web_search", {"query": query.rstrip("?.! ")[:200]})
