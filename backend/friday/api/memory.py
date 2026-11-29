"""Memory & insight endpoints backing the HUD's Memory and Insights panels."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from friday.container import Friday
from friday.memory.models import FACT_CATEGORIES, Fact, Insight

router = APIRouter(prefix="/api", tags=["memory"])


def _friday(request: Request) -> Friday:
    return request.app.state.friday


class FactIn(BaseModel):
    content: str = Field(min_length=3, max_length=1000)
    category: str = "other"
    pinned: bool = False


class FactPatch(BaseModel):
    content: str | None = Field(default=None, min_length=3, max_length=1000)
    category: str | None = None
    pinned: bool | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    clear_previous: bool | None = None


@router.get("/memory/facts")
async def list_facts(request: Request, category: str | None = None) -> list[Fact]:
    return await _friday(request).memory.list_facts(category)


@router.get("/memory/categories")
async def categories() -> list[str]:
    return list(FACT_CATEGORIES)


@router.post("/memory/facts", status_code=201)
async def add_fact(body: FactIn, request: Request) -> Fact:
    fact, _ = await _friday(request).memory.add_fact(
        body.content, body.category, confidence=1.0, source="user", pinned=body.pinned)
    return fact


@router.patch("/memory/facts/{fact_id}")
async def patch_fact(fact_id: int, body: FactPatch, request: Request) -> Fact:
    if body.category is not None and body.category not in FACT_CATEGORIES:
        raise HTTPException(422, f"category must be one of {FACT_CATEGORIES}")
    fact = await _friday(request).memory.update_fact(fact_id, **body.model_dump(exclude_none=True))
    if fact is None:
        raise HTTPException(404, "fact not found")
    return fact


@router.post("/memory/facts/{fact_id}/split", status_code=201)
async def split_fact(fact_id: int, request: Request) -> Fact:
    """Undo an automatic merge: re-create the previous text as its own fact."""
    mem = _friday(request).memory
    fact = await mem.get_fact(fact_id)
    if fact is None or not fact.previous_content:
        raise HTTPException(404, "no merged fact to split")
    restored, _ = await mem.add_fact(fact.previous_content, fact.category, confidence=1.0,
                                     source="user", dedupe=False)
    await mem.update_fact(fact_id, clear_previous=True)
    return restored


@router.delete("/memory/facts/{fact_id}", status_code=204)
async def delete_fact(fact_id: int, request: Request) -> None:
    if not await _friday(request).memory.delete_fact(fact_id):
        raise HTTPException(404, "fact not found")


@router.get("/memory/search")
async def search(q: str, request: Request) -> list[dict]:
    hits = await _friday(request).memory.search_facts(q, k=10, max_distance=0.8)
    return [{"fact": h.fact, "distance": round(h.distance, 3)} for h in hits]


@router.get("/insights")
async def insights(request: Request, include_dismissed: bool = False) -> list[Insight]:
    return await _friday(request).memory.list_insights(include_dismissed=include_dismissed)


@router.post("/insights/{insight_id}/dismiss", status_code=204)
async def dismiss(insight_id: int, request: Request) -> None:
    if not await _friday(request).memory.dismiss_insight(insight_id):
        raise HTTPException(404, "insight not found")


@router.post("/reflection/run")
async def run_reflection(request: Request) -> list[Insight]:
    f = _friday(request)
    async with f.gate.lock:
        return await f.reflection.reflect(force=True)


@router.post("/reflection/briefing")
async def run_briefing(request: Request) -> Insight:
    f = _friday(request)
    async with f.gate.lock:
        return await f.reflection.briefing()


class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@router.post("/chat")
async def chat(body: ChatIn, request: Request) -> dict:
    """Blocking convenience endpoint (curl / scripts). The HUD uses the WebSocket instead."""
    f = _friday(request)
    task = await f.orchestrator.submit_text(body.text, source="api")
    if task:
        await task
    turns = await f.memory.recent_turns(f.orchestrator.session_id, limit=1)
    last = turns[-1] if turns else None
    return {"reply": last.content if last and last.role == "assistant" else "",
            "session_id": f.orchestrator.session_id}
