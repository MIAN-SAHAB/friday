from friday.memory.extractor import FactExtractor, parse_facts
from friday.memory.store import MemoryStore
from tests.fakes import FakeLLM


async def test_add_dedupes_and_updates(memory: MemoryStore):
    f1, created1 = await memory.add_fact("The user prefers green tea in the morning",
                                         "preference", 0.8)
    f2, created2 = await memory.add_fact("the user prefers green tea in the morning.",
                                         "preference", 0.9)
    assert created1 and not created2
    assert f1.id == f2.id
    assert f2.confidence > 0.9
    assert len(await memory.list_facts()) == 1


async def test_resolver_decides_ambiguous_pairs(settings, embedder):
    verdicts = {"Islamabad": "update", "Ali": "different"}
    asked = []

    async def resolver(old: str, new: str):
        asked.append((old, new))
        return next((v for k, v in verdicts.items() if k in new), "different")

    mem = MemoryStore(settings.paths.data, embedder, resolver=resolver)
    city, _ = await mem.add_fact("The user lives in the city of Lahore", "personal")
    moved, created = await mem.add_fact("The user lives in the city of Islamabad", "personal")
    assert not created and moved.id == city.id and "Islamabad" in moved.content
    assert moved.previous_content == "The user lives in the city of Lahore"  # never lost
    kept, created = await mem.add_fact(moved.previous_content, dedupe=False)  # "keep both"
    assert created and kept.id != moved.id
    assert (await mem.update_fact(moved.id, clear_previous=True)).previous_content is None
    await mem.delete_fact(kept.id)
    await mem.add_fact("The user's sibling is named Aisha", "relationship")
    _, created = await mem.add_fact("The user's sibling is named Ali", "relationship")
    assert created and len(await mem.list_facts()) == 3
    assert len(asked) == 2  # only ambiguous pairs reach the LLM


def test_resolver_decision_table():
    from friday.memory.resolver import decide
    assert decide(True, True) == "same"
    assert decide(False, False) == "update"
    assert decide(False, True) == "different"


def test_migration_adds_missing_column(settings, embedder):
    import sqlite3
    db = settings.paths.data / "old.db"
    settings.paths.data.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db) as c:  # a Phase-2-early schema without previous_content
        c.execute("CREATE TABLE fact (id INTEGER PRIMARY KEY, content VARCHAR, category VARCHAR,"
                  " confidence FLOAT, source VARCHAR, pinned BOOLEAN, use_count INTEGER,"
                  " created_at DATETIME, updated_at DATETIME, last_used_at DATETIME)")
    MemoryStore(settings.paths.data, embedder, sqlite_file="old.db")
    with sqlite3.connect(db) as c:
        assert "previous_content" in {r[1] for r in c.execute("PRAGMA table_info(fact)")}


async def test_without_resolver_similar_facts_are_kept(memory: MemoryStore):
    for i in range(5):
        await memory.add_fact(f"The user owns a houseplant named plant{i}", "other")
    assert len(await memory.list_facts()) == 5


async def test_search_ranks_relevant_facts(memory: MemoryStore):
    await memory.add_fact("The user works as a backend engineer in Python", "personal")
    await memory.add_fact("The user's sister is named Aisha", "relationship")
    await memory.add_fact("The user goes to the gym on Mondays and Thursdays", "habit")
    hits = await memory.search_facts("the user works as an engineer")
    assert hits and "engineer" in hits[0].fact.content
    assert hits[0].fact.use_count == 1


async def test_update_delete_and_pin(memory: MemoryStore):
    f, _ = await memory.add_fact("The user likes jazz", "preference")
    await memory.update_fact(f.id, content="The user likes jazz and lo-fi", pinned=True)
    assert [p.content for p in await memory.pinned_facts()] == ["The user likes jazz and lo-fi"]
    assert (await memory.search_facts("lo-fi jazz music"))[0].fact.id == f.id
    assert await memory.delete_fact(f.id)
    assert not await memory.delete_fact(f.id)
    assert await memory.search_facts("lo-fi jazz music") == []


async def test_turns_and_episodes(memory: MemoryStore):
    t = await memory.add_turn("s1", "user", "Help me plan my trip to Skardu")
    await memory.add_turn("s1", "assistant", "Sure, when are you going?")
    await memory.add_turn("s2", "user", "unrelated")
    assert [x.content for x in await memory.recent_turns("s1")] == [
        "Help me plan my trip to Skardu", "Sure, when are you going?"]
    await memory.index_exchange(t, "Sure, when are you going?")
    eps = await memory.search_episodes("trip to Skardu plan")
    assert eps and "Skardu" in eps[0][1]


async def test_insights_roundtrip(memory: MemoryStore):
    i = await memory.add_insight("Overbooked Tuesdays", "You stack 5 meetings every Tuesday.")
    assert [x.title for x in await memory.list_insights()] == ["Overbooked Tuesdays"]
    assert await memory.dismiss_insight(i.id)
    assert await memory.list_insights() == []
    assert len(await memory.list_insights(include_dismissed=True)) == 1


def test_parse_facts_is_lenient():
    raw = 'Here you go: {"facts": [{"content": "The user lives in Lahore", "category": "personal", "confidence": 0.95}, {"content": "maybe sad", "category": "other", "confidence": 0.3}, {"content": "The user codes at night", "category": "weird", "confidence": "0.8"}]}'
    facts = parse_facts(raw)
    assert [f["content"] for f in facts] == ["The user lives in Lahore", "The user codes at night"]
    assert facts[1]["category"] == "other"
    assert parse_facts("not json") == []


async def test_extractor_saves_facts(memory: MemoryStore):
    t1 = await memory.add_turn("s", "user", "I'm learning Rust for a side project called Atlas")
    t2 = await memory.add_turn("s", "assistant", "Nice! How's it going?")
    llm = FakeLLM(['{"facts": [{"content": "The user is learning Rust for a side project called Atlas", "category": "project", "confidence": 0.9}]}'])
    saved = await FactExtractor(llm, memory).extract([t1, t2])
    assert len(saved) == 1 and saved[0].category == "project"
    assert llm.calls[0]["format"]["required"] == ["facts"] and llm.calls[0]["think"] is False
