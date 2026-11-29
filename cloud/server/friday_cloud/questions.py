"""Onboarding questions: who the user is and why they use Friday. Each has suggestion chips
and (where it makes sense) an "Other" text box. Answers feed Friday's context and her own
suggestions."""

from __future__ import annotations

from typing import Any

QUESTIONS: list[dict[str, Any]] = [
    {"id": "name", "title": "What should Friday call you?", "type": "text",
     "placeholder": "Your first name or a nickname", "required": True},
    {"id": "role", "title": "What do you do?", "type": "single", "other": True, "required": True,
     "suggestions": ["Student", "Software developer", "Designer", "Marketer", "Business owner",
                     "Freelancer", "Content creator", "Researcher", "Manager", "Teacher"]},
    {"id": "field", "title": "Which field are you in?", "type": "single", "other": True,
     "suggestions": ["Technology", "Marketing & advertising", "Design & creative", "Education",
                     "Finance", "Healthcare", "E-commerce", "Engineering", "Media", "Sales"]},
    {"id": "goals", "title": "What do you want Friday to help with?", "type": "multi", "other": True,
     "required": True,
     "suggestions": ["Stay organized", "Plan my day", "Manage my calendar", "Reminders & to-dos",
                     "Research & learning", "Writing & content", "Coding & projects",
                     "Build websites", "Creative ideas & images", "Just exploring"]},
    {"id": "focus", "title": "What are you working toward right now?", "type": "multi", "other": True,
     "suggestions": ["Ship a project", "Study for exams", "Grow my business", "Find clients",
                     "Learn a new skill", "Get healthier", "Build better habits", "Launch a product"]},
    {"id": "schedule", "title": "When do you usually get things done?", "type": "single",
     "suggestions": ["Early mornings", "During the day", "Evenings", "Late nights", "It varies"]},
    {"id": "style", "title": "How should Friday talk to you?", "type": "single",
     "suggestions": ["Short and to the point", "Friendly and casual", "Detailed explanations",
                     "Professional"]},
    {"id": "proactive", "title": "Should Friday suggest things on her own?", "type": "single",
     "suggestions": ["Yes, surprise me", "A few times a day", "Only when I ask"]},
    {"id": "notes", "title": "Anything Friday should always remember about you?", "type": "text",
     "placeholder": "e.g. I'm vegetarian, I work from Lahore, my team is 5 people…"},
]

IDS = {q["id"] for q in QUESTIONS}
REQUIRED = {q["id"] for q in QUESTIONS if q.get("required")}


def clean(answers: dict[str, Any]) -> dict[str, Any]:
    """Keep known questions; strings trimmed to 300 chars, lists to 12 items."""
    out: dict[str, Any] = {}
    for k, v in (answers or {}).items():
        if k not in IDS:
            continue
        if isinstance(v, list):
            items = [str(x).strip()[:120] for x in v if str(x).strip()][:12]
            if items:
                out[k] = items
        elif v is not None and str(v).strip():
            out[k] = str(v).strip()[:300]
    return out


def missing(answers: dict[str, Any]) -> list[str]:
    return [q for q in REQUIRED if not answers.get(q)]
