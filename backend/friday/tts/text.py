"""Turn streamed LLM tokens into speakable sentences.

The chunker releases a sentence as soon as it ends, so Friday starts talking while the LLM is
still writing. A long opening clause is cut at a comma to reach the first audio sooner.
"""

from __future__ import annotations

import re

from friday.brain.prompts import is_filler

_ABBREV = re.compile(r"\b(?:mr|mrs|ms|dr|st|vs|etc|e\.g|i\.e|a\.m|p\.m|approx|no)\.$", re.I)
_BOUNDARY = re.compile(r"[.!?…]+[\"')\]]*\s|\n+")
FIRST_CHUNK_MAX = 90   # chars before the first sentence is cut at a comma (latency)


def speakable(text: str) -> str:
    """Strip what shouldn't be read aloud: markdown, URLs, emoji, list bullets."""
    # URL -> its domain; trailing ")" / "." belong to the sentence, not the link
    t = re.sub(r"https?://(?:www\.)?([^/\s)]+)[^\s)]*?(?=[.,;:!?]*(?:\s|\)|$))", r"\1", text)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)                     # [text](link)
    t = re.sub(r"[*_`#>|]+", "", t)
    t = re.sub(r"(?m)^\s*[-•]\s+", "", t)  # bullets (numbers stay: "4." may be the answer)
    t = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", t)    # emoji
    t = t.replace("°C", " degrees Celsius").replace("°F", " degrees Fahrenheit")
    t = t.replace("&", " and ")
    return " ".join(t.split())


class SentenceChunker:
    def __init__(self) -> None:
        self._buf = ""
        self._emitted = 0

    def feed(self, text: str) -> list[str]:
        self._buf += text
        out: list[str] = []
        while True:
            cut = self._next_cut()
            if cut is None:
                break
            out += self._emit(self._buf[:cut])
            self._buf = self._buf[cut:]
        return out

    def flush(self) -> list[str]:
        rest, self._buf = self._buf, ""
        return self._emit(rest)

    def _next_cut(self) -> int | None:
        for m in _BOUNDARY.finditer(self._buf):
            head = self._buf[:m.start() + 1].rstrip()
            if m.group().strip() and _ABBREV.search(head):
                continue  # "Dr. Smith", "9 a.m. tomorrow"
            if re.fullmatch(r"\d+[.)]", head.rsplit("\n", 1)[-1].strip()):
                continue  # "4. Why…" / "1. Buy milk": a number alone is not a sentence
            return m.end()
        if self._emitted == 0 and len(self._buf) > FIRST_CHUNK_MAX:
            comma = self._buf.rfind(", ", 30)
            if comma != -1:
                return comma + 2
        return None

    def _emit(self, raw: str) -> list[str]:
        s = speakable(raw)
        if not s or not re.search(r"\w", s) or is_filler(s):
            return []
        self._emitted += 1
        return [s]
