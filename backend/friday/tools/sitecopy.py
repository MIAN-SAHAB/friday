"""Website copywriting for the next-gsap template, as its own focused model call.

The chat model only fills in a short brief (business, what they do, services). A dedicated
prompt plus an Ollama JSON schema then produces the site's text: always valid JSON with the
right shape, and fresh wording instead of a copy of the template's examples (measured: when the
4B chat model rewrote site.json itself it kept most of the example copy).

Deliberately NOT generated, because they must be true: testimonials, stats, team members,
email / phone / address and social links. They stay as placeholders and are reported back.
"""

from __future__ import annotations

import json
from typing import Any

ICONS = ["chart", "code", "users", "pen", "megaphone", "search", "compass", "camera", "globe",
         "phone", "heart", "spark"]

_s = {"type": "string"}
_link = {"type": "object", "properties": {"label": _s}, "required": ["label"]}

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "tagline": _s,
        "description": _s,
        "hero": {"type": "object", "properties": {
            "eyebrow": _s, "title": _s, "highlight": _s, "subtitle": _s,
            "cta": _link, "secondaryCta": _link},
            "required": ["eyebrow", "title", "highlight", "subtitle", "cta", "secondaryCta"]},
        "marquee": {"type": "array", "items": _s, "minItems": 6, "maxItems": 8},
        "services": {"type": "array", "minItems": 3, "maxItems": 6, "items": {
            "type": "object", "properties": {
                "title": _s, "summary": _s, "details": _s,
                "points": {"type": "array", "items": _s, "minItems": 3, "maxItems": 4},
                "icon": {"type": "string", "enum": ICONS}},
            "required": ["title", "summary", "details", "points", "icon"]}},
        "process": {"type": "array", "minItems": 4, "maxItems": 4, "items": {
            "type": "object", "properties": {"title": _s, "text": _s}, "required": ["title", "text"]}},
        "cta": {"type": "object", "properties": {"title": _s, "text": _s, "button": _link},
                "required": ["title", "text", "button"]},
        "about": {"type": "object", "properties": {
            "title": _s, "intro": _s, "story": _s,
            "values": {"type": "array", "minItems": 4, "maxItems": 4, "items": {
                "type": "object", "properties": {"title": _s, "text": _s}, "required": ["title", "text"]}}},
            "required": ["title", "intro", "story", "values"]},
        "contact": {"type": "object", "properties": {"title": _s, "intro": _s},
                    "required": ["title", "intro"]},
        "colors": {"type": "object", "properties": {"accent": _s, "accent2": _s},
                   "required": ["accent", "accent2"]},
    },
    "required": ["tagline", "description", "hero", "marquee", "services", "process", "cta", "about",
                 "contact", "colors"],
}

PROMPT = """You are a senior website copywriter. Write the text for a modern, animated marketing website.

Business: {name}
What they do: {about}
Services (one card each, in this order): {services}
Audience: {audience}
Tone: {tone}

Rules:
- Specific to this business; no filler like "drive results", "take it to the next level", "unlock".
- Never repeat a phrase across sections. Short, punchy sentences. American English.
- hero.title: 5-9 words; hero.highlight: 2-3 words copied exactly from the title.
- marquee: 6-8 short keywords (1-2 words each) about their work.
- services: exactly the services listed above, each with a one-line summary, a 1-2 sentence detail,
  3-4 short points and the best icon from: {icons}.
- process: 4 steps (one-word titles) describing how they work with clients.
- about.story: 2-3 sentences about how the business works (no invented history, names or numbers).
- Do not invent statistics, awards, client names, testimonials, prices, years or locations.
- colors: two vivid accent colours as hex (#rrggbb) that suit the brand on a dark background.
Return only the JSON object."""


def build_prompt(name: str, about: str, services: list[str], audience: str, tone: str) -> str:
    return PROMPT.format(name=name, about=about, services="; ".join(services),
                         audience=audience or "small and medium businesses",
                         tone=tone or "confident, modern, friendly", icons=", ".join(ICONS))


def to_site(copy: dict[str, Any], name: str) -> dict[str, Any]:
    """Map generated copy onto site.json keys (links keep the template's real page hrefs)."""
    hero = copy["hero"]
    words = hero["title"].split()
    hl = hero.get("highlight", "")
    if not hl or len(hl.split()) > 3 or hl.lower() not in hero["title"].lower():
        hl = " ".join(words[-2:])  # the gradient is for a short phrase, not the whole title
    hero["highlight"] = hl
    out: dict[str, Any] = {
        "brand": {"name": name, "tagline": copy["tagline"], "description": copy["description"]},
        "hero": {"eyebrow": hero["eyebrow"], "title": hero["title"], "highlight": hero["highlight"],
                 "subtitle": hero["subtitle"],
                 "cta": {"label": hero["cta"]["label"], "href": "/contact"},
                 "secondaryCta": {"label": hero["secondaryCta"]["label"], "href": "/services"}},
        "marquee": copy["marquee"],
        "services": copy["services"],
        "process": [{"step": f"0{i + 1}", **p} for i, p in enumerate(copy["process"])],
        "cta": {"title": copy["cta"]["title"], "text": copy["cta"]["text"],
                "button": {"label": copy["cta"]["button"]["label"], "href": "/contact"}},
        "about": {k: copy["about"][k] for k in ("title", "intro", "story", "values")},
        "contact": copy["contact"],
    }
    cols = copy.get("colors", {})
    if all(isinstance(cols.get(k), str) and len(cols[k]) == 7 and cols[k].startswith("#")
           for k in ("accent", "accent2")):
        out["colors"] = {"accent": cols["accent"], "accent2": cols["accent2"]}
    return out


async def write_copy(llm: Any, name: str, about: str, services: list[str], audience: str = "",
                     tone: str = "") -> dict[str, Any]:
    from friday.brain.llm_client import collect

    msgs = [{"role": "user", "content": build_prompt(name, about, services, audience, tone)}]
    res = await collect(llm.chat_stream(msgs, think=False, format=SCHEMA))
    copy = _tidy(json.loads(res.content))
    for svc, wanted in zip(copy.get("services", []), services, strict=False):
        svc["title"] = wanted  # exactly the services the user named
    return to_site(copy, name)


def _tidy(v: Any) -> Any:
    """Strip stray leading punctuation the model sometimes emits (": Social Media")."""
    if isinstance(v, str):
        return v.lstrip(":-–•* ").strip()
    if isinstance(v, list):
        return [_tidy(x) for x in v]
    if isinstance(v, dict):
        return {k: _tidy(x) for k, x in v.items()}
    return v


PLACEHOLDERS = ("testimonials (example quotes and names), stats (example numbers), team members, "
                "email, phone, address and social links")
