"""Worksheets for paper: fair choice, answer key, marking and a follow-up."""

from __future__ import annotations

import json
import random
from collections import Counter

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sympy")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from openjarvis.practice import worksheets  # noqa: E402
from openjarvis.practice.questions import CHAPTERS, kinds, load  # noqa: E402
from openjarvis.server import worksheet_routes  # noqa: E402

URL = "/v1/worksheets"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(worksheet_routes, "get_config_dir", lambda: tmp_path)
    app = FastAPI()
    app.include_router(worksheet_routes.router)
    return TestClient(app)


def _post(client, path="", **body):
    response = client.post(URL + path, json=body)
    assert response.status_code == 200, response.text
    return response.json()


def _topics(names):
    return Counter(load(name).kind.topic for name in names)


def test_questions_are_shared_fairly_among_chapters_and_types():
    topics = ["vectors", "kinematics", "optics"]
    names = worksheets.choose(topics, "", 18, random.Random(1))
    assert _topics(names) == {"kinematics": 6, "optics": 6, "vectors": 6}
    assert set(Counter(name.partition(".")[0] for name in names).values()) == {2}


def test_every_chapter_can_fill_a_sheet_without_a_repeat():
    for topic in CHAPTERS:
        names = worksheets.choose([topic], "", 12, random.Random(2))
        shown = [worksheets._same(q) for q in map(load, names)]
        assert len(names) == 12 and len(set(shown)) == 12, topic


def test_they_are_printed_in_book_order_and_from_easy_to_harder():
    names = worksheets.choose(list(CHAPTERS), "", 40, random.Random(3))
    places = [
        (list(CHAPTERS).index(q.kind.topic), "easy medium hard".index(q.kind.level))
        for q in map(load, names)
    ]
    assert len(names) == 40 and places == sorted(places)


def test_with_few_questions_any_chapter_may_be_left_out():
    first = {
        next(iter(_topics(worksheets.choose(list(CHAPTERS), "", 1, random.Random(n)))))
        for n in range(40)
    }
    assert len(first) > 10


def test_a_sheet_comes_with_its_answer_key(client):
    sheet = _post(client, topics=["kinematics", "vectors"], level="", count=8)
    assert sheet["number"] == 1 and sheet["title"] == "Motion, Vectors"
    assert [q["number"] for q in sheet["questions"]] == list(range(1, 9))
    assert all(q["prompt"] and q["answer"] and q["steps"] for q in sheet["questions"])
    # The same questions every time it is opened, or the key would not fit.
    assert client.get(f"{URL}/1").json() == sheet


def test_only_the_chosen_level(client):
    sheet = _post(client, topics=list(CHAPTERS), level="easy", count=20)
    assert {q["level"] for q in sheet["questions"]} == {"Easy"}
    missing = client.post(URL, json={"topics": ["vectors"], "level": "easy"})
    assert missing.status_code == 404 and "another level" in missing.json()["detail"]


@pytest.mark.parametrize(
    "body",
    [{"topics": []}, {"topics": ["vectors"], "count": 0}, {"topics": ["x"] * 99}],
)
def test_a_sheet_that_makes_no_sense_is_refused(client, body):
    assert client.post(URL, json=body).status_code == 422


def test_the_follow_up_has_new_numbers_for_what_went_wrong(client):
    first = _post(client, topics=["kinematics", "optics"], count=6)
    refused = client.post(f"{URL}/1/follow-up")
    assert refused.status_code == 409 and "First mark" in refused.json()["detail"]

    assert _post(client, "/1/marks", wrong=[5, 2, 2])["wrong"] == [2, 5]
    second = _post(client, "/1/follow-up")
    assert second["number"] == 2 and second["follows"] == 1
    wrong = {q["type"] for q in first["questions"] if q["number"] in (2, 5)}
    counts = Counter(q["type"] for q in second["questions"])
    assert counts == {kind: worksheets.FOLLOW_UP_EACH for kind in wrong}
    assert not {q["id"] for q in first["questions"]} & {
        q["id"] for q in second["questions"]
    }


def test_a_follow_up_has_no_question_of_the_first_sheet():
    for topic in CHAPTERS:
        first = worksheets.choose([topic], "", 6, random.Random(4))
        again = worksheets.choose_again(first, first, random.Random(5))
        assert {n.partition(".")[0] for n in first} == {
            n.partition(".")[0] for n in again
        }
        seen = {worksheets._same(load(name)) for name in first}
        old = [n for n in again if worksheets._same(load(n)) in seen]
        # Only a type with very few versions may come back as it was.
        assert len(old) <= 1, topic


def test_the_key_fits_the_paper_after_the_app_has_changed(client, monkeypatch):
    sheet = _post(client, topics=["optics"], count=3)
    monkeypatch.setattr("openjarvis.practice.questions.load", lambda name: None)
    assert client.get(f"{URL}/1").json() == sheet


def test_a_sheet_from_an_older_version_still_opens(client, tmp_path):
    sheet = _post(client, topics=["optics"], count=3)
    path = tmp_path / "worksheets.json"
    data = json.loads(path.read_text())
    del data["sheets"][0]["printed"]
    path.write_text(json.dumps(data))
    assert client.get(f"{URL}/1").json() == sheet


def test_all_right_needs_no_follow_up(client):
    _post(client, topics=["optics"], count=3)
    assert _post(client, "/1/marks", wrong=[])["wrong"] == []
    assert client.post(f"{URL}/1/follow-up").status_code == 409


def test_a_follow_up_never_grows_beyond_one_sheet():
    names = [f"{kind}.1" for kind in kinds()][: worksheets.MOST_QUESTIONS]
    for wrong in (names, names[:15], names[:1]):
        again = worksheets.choose_again(wrong)
        assert len(wrong) <= len(again) <= worksheets.MOST_QUESTIONS


def _weak(client):
    return client.get(URL).json()["weak"]


def test_marked_sheets_show_what_to_teach_next(client):
    sheet = _post(client, topics=["kinematics", "optics"], count=8)
    assert not _weak(client)  # not marked yet
    optics = [q["number"] for q in sheet["questions"] if q["topic"] == "optics"]
    _post(client, "/1/marks", wrong=optics[:3])
    (weak,) = _weak(client)
    first_wrong = sheet["questions"][optics[0] - 1]
    assert weak == {
        "topic": "optics",
        "chapter": "Ray and wave optics",
        "right": 1,
        "answered": 4,
        "example": first_wrong["prompt"],
    }


def test_a_chapter_that_goes_well_now_is_no_longer_weak(client):
    first = _post(client, topics=["optics"], count=4)
    _post(client, "/1/marks", wrong=[1, 2, 3, 4])
    second = _post(client, "/weak")
    assert second["follows"] is None and second["title"] == "Ray and wave optics"
    assert {q["type"] for q in second["questions"]} == {
        q["type"] for q in first["questions"]
    }
    prompts = [{q["prompt"] for q in sheet["questions"]} for sheet in (first, second)]
    assert not prompts[0] & prompts[1]
    # Until the new sheet comes back, the chapter stays on the list.
    assert _weak(client)
    _post(client, "/2/marks", wrong=[])
    assert not _weak(client)
    assert client.post(f"{URL}/weak").status_code == 409


def test_a_few_answers_say_little_about_a_chapter(client):
    _post(client, topics=["optics"], count=2)
    _post(client, "/1/marks", wrong=[1, 2])
    assert not _weak(client)


def test_the_weakest_chapters_come_first_and_only_a_few():
    def sheet(topic, wrong):
        names = worksheets.choose([topic], "", 4, random.Random(6))
        return worksheets.Worksheet(1, "2026-12-26", [topic], names, wrong=wrong)

    sheets = [
        sheet("optics", [1, 2]),
        sheet("vectors", [1, 2, 3, 4]),
        sheet("kinematics", [1, 2, 3]),
        sheet("integrals", [1, 3, 4]),
        sheet("probability", []),
    ]
    sheets[0].questions.append("a_type_of_an_older_version.1")
    weak = worksheets.weak_chapters(sheets)
    assert [w.topic for w in weak] == ["vectors", "kinematics", "integrals"]
    assert [w.right for w in weak] == [0, 1, 1]


def test_marks_must_fit_the_sheet(client):
    _post(client, topics=["optics"], count=3)
    assert client.post(f"{URL}/1/marks", json={"wrong": [4]}).status_code == 422
    assert client.post(f"{URL}/9/marks", json={"wrong": [1]}).status_code == 404
    assert client.get(f"{URL}/9").status_code == 404


def test_a_number_on_paper_is_never_used_again(client):
    for _ in range(2):
        _post(client, topics=["optics"], count=2)
    assert client.delete(f"{URL}/2").json() == {"removed": True}
    assert client.delete(f"{URL}/2").json() == {"removed": False}
    assert _post(client, topics=["optics"], count=2)["number"] == 3
    numbers = [s["number"] for s in client.get(URL).json()["worksheets"]]
    assert numbers == [3, 1]


def test_the_learners_own_mistake_book_is_left_alone(client, tmp_path):
    _post(client, topics=["optics"], count=3)
    _post(client, "/1/marks", wrong=[1])
    assert [p.name for p in tmp_path.iterdir()] == ["worksheets.json"]
    # Nothing in the file could name a learner.
    (sheet,) = json.loads((tmp_path / "worksheets.json").read_text())["sheets"]
    assert set(sheet) == {
        "number", "made", "topics", "questions", "level", "follows", "wrong", "printed"
    }  # fmt: skip


def test_other_websites_cannot_make_sheets(client):
    response = client.post(
        URL, json={"topics": ["optics"]}, headers={"Origin": "https://evil.example"}
    )
    assert response.status_code == 403
