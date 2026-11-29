"""Decide how a new fact relates to a similar existing one.

Embedding distance alone can't tell an UPDATE ("lives in Lahore" -> "lives in Islamabad",
d=0.090 with nomic-embed-text) from two DIFFERENT facts ("plant 1" vs "plant 2", d=0.062), so
ambiguous pairs get a tiny constrained LLM call.

Asking a 4B model to pick same/update/different directly biased it toward "update", which
silently deletes a true fact. Two plain yes/no questions turned out more reliable; the verdict
is derived in code, and any doubt resolves to "different" (keeping both is the safe error).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from typing import Literal

from friday.brain.llm_client import LLM

log = logging.getLogger(__name__)

Relation = Literal["same", "update", "different"]
Resolver = Callable[[str, str], Awaitable[Relation]]

SCHEMA = {
    "type": "object",
    "properties": {
        "same_information": {"type": "boolean"},
        "both_true_at_once": {"type": "boolean"},
    },
    "required": ["same_information", "both_true_at_once"],
}

PROMPT = """Two notes about the same person:
A: {old}
B: {new}

same_information: do A and B say exactly the same thing in different words?
both_true_at_once: could A and B BOTH be true at the same moment?
  (A person can own several plants, have several dogs, go to the gym on several days, and
  have both a sister and a brother -> true. A person lives in only one city, has one current
  age, one current employer and one favourite of a thing -> false.)

Reply as JSON."""


def decide(same_information: bool, both_true_at_once: bool) -> Relation:
    if same_information:
        return "same"
    if not both_true_at_once:
        return "update"
    return "different"


def llm_resolver(llm: LLM) -> Resolver:
    async def resolve(old: str, new: str) -> Relation:
        try:
            r = await llm.chat([{"role": "user", "content": PROMPT.format(old=old, new=new)}],
                               think=False, format=SCHEMA)
            data = json.loads(r.content)
            return decide(bool(data["same_information"]), bool(data["both_true_at_once"]))
        except Exception as exc:  # LLM down / bad JSON: keep both rather than lose data
            log.warning("Fact resolver failed (%s); keeping both facts", exc)
            return "different"

    return resolve
