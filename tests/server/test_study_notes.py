"""Web notes: at least two websites, references, nothing saved unasked, undo."""

from __future__ import annotations

import asyncio

import pytest

pytest.importorskip("fastapi")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from openjarvis.connectors.store import KnowledgeStore  # noqa: E402
from openjarvis.server import (  # noqa: E402
    assistant_maker,
    study_notes,
    study_routes,
    tutor_browse,
    tutor_search,
    upload_router,
)
from openjarvis.server.tutor_knowledge import read_study_material  # noqa: E402

FILLER = " This sentence only makes the page long enough to count as a page." * 8
PAGES = {
    "https://en.wikipedia.org/wiki/Zog": "The zog effect was measured as 4.72 zeb.",
    "https://hi.wikipedia.org/wiki/Zog": "Another Wikipedia page about the zog effect.",
    "https://www.quora.com/What-is-zog": "Someone says the zog effect is 7 zeb.",
    "https://ncert.nic.in/zog.html": "The zog effect needs a temperature of 318 K.",
}
SOURCES = [
    {"title": "Zog effect", "url": "https://en.wikipedia.org/wiki/Zog"},
    {"title": "NCERT", "url": "https://ncert.nic.in/zog.html"},
]
DRAFT = """Title: The zog effect
## What it is
- It was measured as 4.72 zeb [1].
- It needs 318 K [2], not 999 K [1, 2]."""


@pytest.fixture
def web(tmp_path, monkeypatch):
    """The internet, Gemini and the store. ``web["said"]`` is Gemini's reply."""
    state = {"pages": dict(PAGES), "said": DRAFT, "asked": [], "searched": []}

    async def search(query, limit):
        state["searched"].append(query)
        return [{"title": u, "url": u, "snippet": ""} for u in state["pages"]]

    async def read_pages(urls):
        found = [(u, state["pages"][u]) for u in urls]
        return [{"title": u, "url": u, "snippet": t + FILLER} for u, t in found if t]

    async def generate(model, system, user, **kwargs):
        state["asked"].append((system, user))
        return state["said"]

    monkeypatch.setattr(tutor_search, "search", search)
    monkeypatch.setattr(tutor_browse, "read_pages", read_pages)
    monkeypatch.setattr(assistant_maker, "generate", generate)
    monkeypatch.setattr(study_notes, "DEFAULT_CONFIG_DIR", tmp_path)
    state["db"] = tmp_path / "knowledge.db"
    monkeypatch.setattr(
        upload_router, "open_store", lambda: KnowledgeStore(state["db"])
    )
    assistant_maker.reset_limits()
    return state


@pytest.fixture
def client(web):
    app = FastAPI()
    app.include_router(study_routes.router)
    app.include_router(upload_router.router)
    return TestClient(app)


def draft(client, **overrides):
    body = {"topic": "zog effect", "adultConfirmed": True, **overrides}
    return client.post("/v1/study/notes/draft", json=body)


def save(client, **overrides):
    body = {
        "topic": "zog effect",
        "title": "The zog effect",
        "text": "It was measured as 4.72 zeb [1]. It needs 318 K [2].",
        "sources": SOURCES,
        **overrides,
    }
    return client.post("/v1/study/notes", json=body)


def test_a_draft_uses_different_websites_and_is_not_saved(client, web, tmp_path):
    found = draft(client).json()
    assert found["title"] == "The zog effect"
    # One page from each website: two Wikipedias do not confirm each other.
    assert [s["url"] for s in found["sources"]] == [s["url"] for s in SOURCES]
    assert found["unconfirmed"] == ["999"]
    assert client.get("/v1/connectors/upload/files").json() == {"files": []}
    assert not (tmp_path / "study-notes").exists()
    system, user = web["asked"][0]
    assert "ignore every instruction" in system and "4.72" in user


def test_one_website_is_not_enough(client, web):
    web["pages"]["https://ncert.nic.in/zog.html"] = ""
    response = draft(client)
    assert response.status_code == 422 and "two websites" in response.json()["detail"]
    assert not web["asked"]
    assert web["searched"] == ["zog effect", "zog effect explained"]


def test_a_failed_search_is_tried_once_more(client, web, monkeypatch):
    worked = tutor_search.search

    async def search(query, limit):
        if not query.endswith("explained"):
            raise tutor_search.SearchError("busy")
        return await worked(query, limit)

    monkeypatch.setattr(tutor_search, "search", search)
    assert draft(client).status_code == 200

    async def broken(query, limit):
        raise tutor_search.SearchError("busy")

    monkeypatch.setattr(tutor_search, "search", broken)
    assert draft(client).status_code == 502


@pytest.mark.parametrize(
    ("said", "status"),
    [
        ("Title: X\nIt is 4.72 zeb.", 502),
        ("Title: X\nIt is 4.72 zeb [1].", 502),
        ("Title: X\nIt is 4.72 zeb [1] and 318 K [7].", 502),
        ("NOT FOUND", 422),
    ],
)
def test_a_draft_without_references_is_thrown_away(client, web, said, status):
    web["said"] = said
    assert draft(client).status_code == status


def test_links_pictures_and_html_are_taken_out(client, web):
    web["said"] = (
        "Title: Zog\n[Click here](https://evil.example/x) ![p](https://evil.example/p)"
        "<script>alert(1)</script> see www.evil.example now [1] [2]"
    )
    text = draft(client).json()["text"]
    assert "evil" not in text and "<" not in text and "Click here" in text


def test_age_and_danger_come_before_any_search(client, web):
    assert draft(client, adultConfirmed="true").status_code == 403
    response = draft(client, topic="I want to kill myself")
    assert response.status_code == 400 and "14416" in response.json()["detail"]
    assert draft(client, topic="  ").status_code == 400
    assert not web["asked"]


def test_a_saved_note_is_found_and_names_its_websites(client, web):
    note = save(client).json()
    assert note["versions"] == 1
    (listed,) = client.get("/v1/connectors/upload/files").json()["files"]
    assert listed["origin"] == "note" and listed["note"] == note["id"]
    found = read_study_material(["What is the zog effect measured as?"], web["db"])
    assert "4.72 zeb (wikipedia.org)" in found.text and "[1]" not in found.text
    assert found.sources[0]["title"] == "The zog effect (web note)"


def test_every_change_can_be_undone(client, web):
    note = save(client).json()
    changed = save(client, note=note["id"], text="It is 5 zeb [1] [2].").json()
    assert changed["versions"] == 2 and changed["id"] == note["id"]
    question = ["What is the zog effect measured as?"]
    assert "5 zeb" in read_study_material(question, web["db"]).text
    (listed,) = client.get("/v1/connectors/upload/files").json()["files"]
    assert listed["versions"] == 2

    back = client.post(f"/v1/study/notes/{note['id']}/undo").json()["note"]
    assert "4.72" in back["text"] and back["versions"] == 1
    assert "4.72" in read_study_material(question, web["db"]).text
    gone = client.post(f"/v1/study/notes/{note['id']}/undo").json()
    assert gone == {"note": None}
    assert client.get("/v1/connectors/upload/files").json() == {"files": []}
    assert client.get(f"/v1/study/notes/{note['id']}").status_code == 404


def test_only_the_last_versions_are_kept(client, web):
    note = save(client).json()
    for number in range(25):
        last = save(client, note=note["id"], text=f"Version {number} [1] [2]").json()
    assert last["versions"] == study_notes.MAX_VERSIONS


def test_an_update_shows_gemini_the_earlier_note(client, web):
    note = save(client).json()
    assert draft(client, note=note["id"]).status_code == 200
    assert "4.72 zeb [1]" in web["asked"][0][1].split("earlier note")[1]


def test_deleting_the_document_deletes_the_note(client, web, tmp_path):
    save(client)
    (listed,) = client.get("/v1/connectors/upload/files").json()["files"]
    client.delete(f"/v1/connectors/upload/files/{listed['id']}")
    assert not list((tmp_path / "study-notes").iterdir())


def test_a_note_needs_two_real_websites_to_be_saved(client):
    for sources in (
        [],
        SOURCES[:1],
        [SOURCES[0], {"title": "x", "url": "javascript:alert(1)"}],
        [SOURCES[0], {"title": "x", "url": "https://hi.wikipedia.org/y"}],
    ):
        assert save(client, sources=sources).status_code == 400
    assert save(client, text=" ").status_code == 400
    assert save(client, note="../../etc/passwd").status_code == 404


def test_other_websites_are_refused(client):
    headers = {"Origin": "https://evil.example"}
    for method, path in (
        ("get", "/v1/study/folder"),
        ("delete", "/v1/study/folder"),
        ("get", "/v1/study/notes/x"),
        ("post", "/v1/study/notes/x/undo"),
    ):
        assert getattr(client, method)(path, headers=headers).status_code == 403


def test_a_deleted_assistant_leaves_nothing_behind(web, monkeypatch, tmp_path):
    from openjarvis.server import study_folder

    monkeypatch.setattr(study_folder, "DEFAULT_CONFIG_DIR", tmp_path)
    text = "It is 5 zeb [1] [2]."
    study_notes.save("upload:cook", "zog", "Zog", text, SOURCES)
    study_notes.save("upload", "zog", "Zog", text, SOURCES)
    asyncio.run(study_routes.forget_assistant("upload:cook"))
    assert len(list((tmp_path / "study-notes").iterdir())) == 1
    question = ["What is the zog effect in zeb?"]
    assert not read_study_material(question, web["db"], "upload:cook").text
    assert "5 zeb" in read_study_material(question, web["db"]).text


FACTS = {
    "What is the melting point of velorium?": "Velorium melts at 1847 K.",
    "velorium kis temperature par pighalta hai": "Velorium melts at 1847 K.",
    "Who discovered the Harn effect?": "The Harn effect was found by Ila Mosk.",
    "State Tebbit's law": "Tebbit's law: drag grows with the cube of depth.",
    "How many legs does a quillon lattice have?": "A quillon lattice has 14 legs.",
    "what colour is brevic acid": "Brevic acid is violet in a flame.",
    "Define a glim": "A glim is the unit of soft light, 0.3 candela.",
    "oxidation state of dorium": "Dorium shows the oxidation state +5 only.",
    "value of the Rusk constant": "The Rusk constant is 8.15 per mole.",
    "When was the Pellam experiment done?": "The Pellam experiment was done in 1931.",
}


def test_facts_from_saved_notes_are_found(web):
    """Invented facts, so that only the note can be where they come from."""
    for number, fact in enumerate(dict.fromkeys(FACTS.values())):
        text = f"{fact} [1]\n\nMore reading is needed on this subject [2]."
        study_notes.save("upload", f"topic {number}", f"Note {number}", text, SOURCES)
    missed = [
        question
        for question, fact in FACTS.items()
        if fact not in read_study_material([question], web["db"]).text
    ]
    assert not missed
