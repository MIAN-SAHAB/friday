"""Decide per request whether Friday should use thinking mode.

Thinking costs several seconds before the first spoken word, so quick conversational turns skip
it; analysis, planning, comparison and multi-step questions get it. Heuristic on purpose: it
runs in microseconds and is easy to tune. Users can always force it ("think about ...").
"""

from __future__ import annotations

import re

from friday.config import LLMCfg

_FORCE_ON = re.compile(r"\b(think (hard|carefully|about|it through)|reason through|deep dive)\b", re.I)
_FORCE_OFF = re.compile(r"\b(quick(ly)?|briefly|just tell me|short answer)\b", re.I)
_ANALYTIC = re.compile(
    r"\b(analy[sz]e|analysis|plan|planning|compare|comparison|pros and cons|trade-?offs?|"
    r"should i|which (one|is better)|why|explain|strategy|prioriti[sz]e|optimi[sz]e|debug|"
    r"figure out|evaluate|recommend|suggest|review|schedule|reschedule|conflict|organi[sz]e|"
    r"calculate|estimate|step by step)\b",
    re.I,
)


def should_think(text: str, cfg: LLMCfg) -> bool:
    if cfg.think_mode == "always":
        return True
    if cfg.think_mode == "never":
        return False
    if _FORCE_ON.search(text):
        return True
    if _FORCE_OFF.search(text):
        return False
    if _ANALYTIC.search(text):
        return True
    return len(text.split()) > 45  # long, multi-part requests
