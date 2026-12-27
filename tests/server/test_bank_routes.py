"""The tutor's own questions: adding a file, checking it, and printing from it."""

from __future__ import annotations

import base64
import random
import time

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("pypdfium2")
pytest.importorskip("multipart")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from openjarvis.practice import bank  # noqa: E402
from openjarvis.practice.bank import BankQuestion  # noqa: E402
from openjarvis.practice.chapter_words import suggest  # noqa: E402
from openjarvis.server import bank_routes, worksheet_routes  # noqa: E402
from tests.server.question_pdf import paper, pdf, question  # noqa: E402

BANK = "/v1/question-bank"
SHEETS = "/v1/worksheets"


@pytest.fixture
def client(tmp_path, monkeypatch):
    for module in (bank_routes, worksheet_routes):
        monkeypatch.setattr(module, "get_config_dir", lambda: tmp_path)
    monkeypatch.setattr(bank_routes, "_work", bank_routes._Work())
    app = FastAPI()
    app.include_router(worksheet_routes.router)
    app.include_router(bank_routes.router)
    return TestClient(app)


def _add(client, data=None, name="Gravitation DPP.pdf", **form):
    response = client.post(
        f"{BANK}/files",
        files={"file": (name, data or paper(), "application/pdf")},
        data={"chapter": "gravitation", "level": "main", **form},
    )
    if response.status_code != 202:
        return response
    for _ in range(200):
        work = client.get(f"{BANK}/working").json()["working"]
        if not work["busy"]:
            return work
        time.sleep(0.05)
    raise AssertionError("the file was not read in time")


def _ready(client, **form):
    file = _add(client, **form)["file"]
    assert client.post(f"{BANK}/files/{file}/approve").json()["left"] == 0
    return file


def _sheet(client, path="", **body):
    response = client.post(SHEETS + path, json=body)
    assert response.status_code == 200, response.text
    return response.json()


def _from_bank(client, **body):
    chosen = {"source": "bank", "topics": ["gravitation"], "count": 3}
    return _sheet(client, **{**chosen, **body})


def _ids(sheet):
    return [question["id"] for question in sheet["questions"]]


def test_a_file_is_cut_into_questions_to_look_at(client):
    work = _add(client)
    assert work["error"] == "" and work["pages"] == 3
    file = client.get(f"{BANK}/files/{work['file']}").json()
    assert file["name"] == "Gravitation DPP.pdf" and file["count"] == 8
    assert file["new"] == 8 and file["ready"] == file["lacking"] == 0
    first = file["questions"][0]
    assert first["answer"] == "B" and first["asksFor"] == "choice"
    assert first["chapter"] == "gravitation" and first["state"] == "new"
    (picture,) = first["pictures"]
    png = base64.b64decode(picture["src"].removeprefix("data:image/png;base64,"))
    assert png.startswith(b"\x89PNG") and picture["width"] > 100
    # Nothing can be printed before the tutor has looked at it.
    body = {"source": "bank", "topics": ["gravitation"]}
    assert client.post(SHEETS, json=body).status_code == 404
    whole = client.get(BANK).json()
    assert whole["ready"] == 0 and whole["chapters"] == {}
    allowed = client.post(f"{BANK}/files/{work['file']}/approve").json()
    assert allowed == {"allowed": 8, "left": 0}
    assert client.get(BANK).json()["chapters"] == {"gravitation": {"main": 8}}


def test_the_bank_and_its_pictures_are_private(client, tmp_path):
    _add(client)
    folder = tmp_path / "question-bank"
    assert folder.stat().st_mode & 0o777 == 0o700
    assert all(f.stat().st_mode & 0o777 == 0o600 for f in folder.iterdir())
    store = bank_routes.the_bank()
    for name in ("../worksheets.json", "bank.json", "file-1.pdf", "1-q9.png"):
        assert store.picture(name) is None


def test_files_that_cannot_be_used(client, tmp_path):
    assert _add(client, b"only words").status_code == 422
    assert _add(client, chapter="nothing").status_code == 422
    assert _add(client, level="nothing").status_code == 422
    assert _add(client)["error"] == ""
    again = _add(client, name="Copy.pdf")
    assert again.status_code == 422 and "Gravitation DPP.pdf" in again.json()["detail"]
    empty = _add(client, pdf([[(40, 90, "Only some notes on this page.")]]))
    # The file stays, so that the tutor can cut its questions out by hand.
    assert client.get(f"{BANK}/files/{empty['file']}").json()["count"] == 0
    bank_routes._work.busy = True
    assert _add(client, pdf([question(1, 40, 90)])).status_code == 409


def test_other_web_pages_cannot_change_the_bank(client):
    headers = {"Origin": "https://example.com"}
    files = {"file": ("a.pdf", paper())}
    assert client.post(f"{BANK}/files", files=files, headers=headers).status_code == 403


def test_a_file_that_is_too_large_is_refused(client, monkeypatch):
    monkeypatch.setattr(bank_routes, "MAX_FILE_BYTES", 100)
    assert _add(client).status_code == 413
    monkeypatch.setattr(bank_routes, "_OVERHEAD", 0)
    assert _add(client).status_code == 413


def test_what_a_question_lacks_must_be_added_first(client):
    asked = [x for n in (1, 2) for x in question(n, 40, n * 120)]
    file = _add(client, pdf([asked]), chapter="")["file"]
    first, second = client.get(f"{BANK}/files/{file}").json()["questions"]
    # Told by its words, and only suggested.
    assert first["chapter"] == "optics" and first["lacks"] == "answer"
    url = f"{BANK}/questions/{first['id']}"
    refused = client.put(url, json={"ready": True})
    assert refused.status_code == 409 and "answer" in refused.json()["detail"]
    assert client.put(url, json={"answer": "E"}).status_code == 422
    changed = client.put(url, json={"answer": "b", "ready": True}).json()
    assert changed["answer"] == "B" and changed["state"] == "ready"
    # Without its answer it cannot stay.
    assert client.put(url, json={"answer": ""}).json()["state"] == "new"
    number = client.put(url, json={"asksFor": "number", "answer": "−2.5"}).json()
    assert number["answer"] == "-2.5"
    assert client.put(url, json={"asksFor": "several"}).json()["answer"] == ""
    assert client.put(url, json={"chapter": "nothing"}).status_code == 422
    left = client.post(f"{BANK}/files/{file}/approve").json()
    assert left == {"allowed": 0, "left": 2}
    assert client.put(f"{BANK}/questions/99", json={}).status_code == 404


def test_a_whole_key_can_be_given_at_once(client):
    asked = [x for n in (1, 2, 3) for x in question(n, 40, n * 120)]
    file = _add(client, pdf([asked]))["file"]
    given = {"1": "2", "2": "AC", "3": "12.5", "9": "A"}
    url = f"{BANK}/files/{file}/answers"
    assert client.post(url, json={"answers": given}).json() == {"check": [9]}
    found = client.get(f"{BANK}/files/{file}").json()["questions"]
    # The second option is B here, whatever the key calls it.
    assert [q["answer"] for q in found] == ["B", "AC", "12.5"]
    assert [q["asksFor"] for q in found] == ["choice", "several", "number"]
    # An answer that was there before is pointed out.
    assert client.post(url, json={"answers": {"1": "D"}}).json() == {"check": [1]}


def test_a_question_can_be_cut_by_hand(client):
    file = _add(client)["file"]
    page = client.get(f"{BANK}/files/{file}/pages/1").json()
    assert page["pages"] == 3 and page["src"].startswith("data:image/png")
    assert client.get(f"{BANK}/files/{file}/pages/4").status_code == 404
    url = f"{BANK}/files/{file}/cut"
    frame = {"page": 1, "left": 0.05, "top": 0.09, "right": 0.9, "bottom": 0.18}
    new = client.post(url, json={"frames": [frame], "number": 9}).json()
    assert new["number"] == 9 and new["state"] == "new" and new["lacks"] == "answer"
    shown = client.get(f"{BANK}/files/{file}").json()["questions"]
    # In its place among the others of the first page.
    assert [q["number"] for q in shown] == [1, 2, 3, 4, 9, 5, 6, 7, 8]
    assert [q["page"] for q in shown] == [1] * 5 + [2] * 4
    first = client.get(f"{BANK}/files/{file}").json()["questions"][0]
    body = {"frames": [frame, frame], "question": first["id"], "solution": True}
    again = client.post(url, json=body).json()
    assert len(again["solution"]) == 2 and again["pictures"] == first["pictures"]
    body = {"frames": [frame], "question": first["id"]}
    assert client.post(url, json=body).json()["pictures"] != first["pictures"]
    blank = {**frame, "top": 0.95, "bottom": 0.96, "right": 0.2}
    assert client.post(url, json={"frames": [blank]}).status_code == 422
    assert client.post(url, json={"frames": [frame], "question": 99}).status_code == 404


def test_a_sheet_from_the_bank_has_new_questions_first(client):
    _ready(client)
    one, two = _from_bank(client), _from_bank(client)
    assert one["title"] == "Gravitation" and one["count"] == 3
    question_ = one["questions"][0]
    assert question_["subject"] == "Physics" and question_["level"] == "JEE Main"
    assert question_["pictures"][0]["src"].startswith("data:image/png")
    assert question_["prompt"] == "" and question_["answer"] in "ABCD"
    assert not set(_ids(one)) & set(_ids(two))
    # Two are left; the third comes from the oldest sheet.
    three = _from_bank(client)
    assert len(set(_ids(three)) & set(_ids(one))) == 1
    assert not set(_ids(three)) & set(_ids(two))
    # Another student has seen none of them, so any may come, but no more than 8.
    assert _from_bank(client, count=40)["count"] == 8
    wrong = {"source": "bank", "topics": ["gravitation"], "level": "advanced"}
    assert client.post(SHEETS, json=wrong).status_code == 404


def test_what_was_lost_is_practised_from_the_bank(client):
    _ready(client)
    sheet = _from_bank(client, count=4)
    _sheet(client, "/1/marks", wrong=[1, 2], skipped=[3], reasons={"1": "concept"})
    (weak,) = client.get(SHEETS).json()["weak"]
    assert weak["chapter"] == "gravitation" and weak["hasQuestions"]
    assert weak["answered"] == 4 and weak["right"] == 1 and weak["example"] == ""
    again = _sheet(client, "/1/follow-up")
    # Two for each that was lost, the four new ones first.
    assert again["count"] == 6 and again["follows"] == 1
    assert len(set(_ids(again)) & set(_ids(sheet))) == 2
    assert _sheet(client, "/weak")["title"] == "Gravitation"


def test_a_test_is_followed_by_questions_of_the_bank_and_of_jarvis(client):
    _ready(client)
    marks = {"wrong": [1, 2, 3], "chapters": {"1": "gravitation", "2": "optics"}}
    test = {"name": "Mock 1", "exam": "main", "count": 75, **marks}
    assert client.post(f"{SHEETS}/tests", json=test).status_code == 200
    sheet = _sheet(client, "/tests/1/follow-up")
    topics = [question["topic"] for question in sheet["questions"]]
    assert topics == ["gravitation"] * 3 + ["optics"] * 3
    known = {c["id"]: c for c in client.get(f"{SHEETS}/chapters").json()}
    assert known["gravitation"]["hasQuestions"] and known["optics"]["hasQuestions"]
    assert not known["waves"]["hasQuestions"]


def test_printed_papers_keep_what_is_removed(client, tmp_path):
    file = _ready(client)
    sheet = _from_bank(client, count=2)
    used = int(sheet["questions"][0]["id"].partition(".")[2])
    assert client.delete(f"{BANK}/questions/{used}").json() == {"removed": True}
    assert client.get(f"{BANK}/files/{file}").json()["count"] == 7
    assert used not in [int(i[5:]) for i in _ids(_from_bank(client, count=40))]
    client.delete(f"{SHEETS}/2")
    assert client.delete(f"{BANK}/files/{file}").json() == {"removed": True}
    whole = client.get(BANK).json()
    assert whole["files"] == [] and whole["ready"] == 0
    assert client.get(f"{SHEETS}/1").json()["questions"] == sheet["questions"]
    # Only the pictures of that sheet are left, and the list.
    left = {path.name for path in (tmp_path / "question-bank").iterdir()}
    assert left == {"bank.json", *(f"{i[5:]}-q1.png" for i in _ids(sheet))}
    assert client.delete(f"{BANK}/files/{file}").json() == {"removed": False}


def test_a_question_that_was_cut_again_keeps_its_picture_on_old_papers(client):
    file = _ready(client)
    sheet = _from_bank(client, count=1)
    id_ = int(_ids(sheet)[0][5:])
    frame = {"page": 1, "left": 0, "top": 0, "right": 1, "bottom": 0.3}
    body = {"frames": [frame], "question": id_}
    assert client.post(f"{BANK}/files/{file}/cut", json=body).status_code == 200
    assert client.get(f"{SHEETS}/1").json()["questions"] == sheet["questions"]


def test_a_follow_up_is_not_harder_than_what_was_lost():
    questions = [
        BankQuestion(n, 1, n, chapter="waves", level=level, answer="A", state="ready")
        for n, level in enumerate(["board", "main", "advanced"] * 6, 1)
    ]
    levels = {question.name: question.level for question in questions}

    def after(*losses, **more):
        return bank.choose_again(questions, losses, rng=random.Random(1), **more)

    assert {levels[n] for n in after(("waves", "main"))} <= {"board", "main"}
    assert len(after(("waves", "main"))) == bank.AGAIN_LEAST
    # From a test the level is not known.
    many = after(*[("waves", "")] * 9)
    assert len(many) == bank.AGAIN_MOST
    assert "advanced" in {levels[name] for name in many}
    assert [levels[name] for name in many] == sorted(
        (levels[name] for name in many), key=list(bank.LEVELS).index
    )
    assert after(("optics", "main")) == [] and len(after(("waves", ""), limit=2)) == 2


@pytest.mark.parametrize(
    ("text", "chapter"),
    [
        ("The escape velocity from a planet of radius R is", "gravitation"),
        ("Two dice are thrown. The probability that the sum is 7", "probability"),
        ("The IUPAC name of the complex [Co(NH3)6]Cl3 is", "coordination"),
        ("Its value is nearly", ""),
    ],
)
def test_a_chapter_is_suggested_by_the_words(text, chapter):
    assert suggest(text) == chapter
