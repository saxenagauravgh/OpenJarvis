"""Worksheets for paper: fair choice, answer key, marking and a follow-up."""

from __future__ import annotations

import json
import random
from collections import Counter
from datetime import date

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sympy")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from openjarvis.practice import results, syllabus, worksheets  # noqa: E402
from openjarvis.practice.questions import (  # noqa: E402
    CHAPTERS,
    SUBJECTS,
    kinds,
    load,
    trivial,
)
from openjarvis.practice.results import Loss, Marks, Test, Worksheet  # noqa: E402
from openjarvis.server import bank_routes, worksheet_routes  # noqa: E402

URL = "/v1/worksheets"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(worksheet_routes, "get_config_dir", lambda: tmp_path)
    monkeypatch.setattr(bank_routes, "get_config_dir", lambda: tmp_path)
    app = FastAPI()
    app.include_router(worksheet_routes.router)
    return TestClient(app)


def _post(client, path="", **body):
    response = client.post(URL + path, json=body)
    assert response.status_code == 200, response.text
    return response.json()


def _topics(names):
    return Counter(load(name).kind.topic for name in names)


def _types(names):
    return Counter(name.partition(".")[0] for name in names)


def _lost(names, reason=""):
    return [Loss(load(name).kind.topic, name, reason) for name in names]


def test_questions_are_shared_fairly_among_chapters_and_types():
    topics = ["vectors", "kinematics", "optics"]
    names = worksheets.choose(topics, "", 18, random.Random(1))
    assert _topics(names) == {"kinematics": 6, "optics": 6, "vectors": 6}
    assert set(Counter(name.partition(".")[0] for name in names).values()) == {2}


def test_every_chapter_can_fill_a_sheet_without_a_repeat():
    for topic in CHAPTERS:
        types = sum(kind.topic == topic for kind in kinds().values())
        names = worksheets.choose([topic], "", 9, random.Random(2))
        shown = [worksheets._same(q) for q in map(load, names)]
        assert len(names) == 9 and len(set(shown)) == 9, topic
        # A long sheet is cut short rather than filled with the same few types.
        names = worksheets.choose([topic], "", 40, random.Random(2))
        most = worksheets.MOST_OF_A_KIND
        assert len(names) <= types * most
        assert max(_types(names).values()) <= most


def test_a_new_sheet_has_no_question_of_the_earlier_ones():
    first = worksheets.choose(["kinematics"], "medium", 15, random.Random(1))
    second = worksheets.choose(["kinematics"], "medium", 15, random.Random(1), first)
    old, new = ({worksheets._same(load(n)) for n in names} for names in (first, second))
    assert len(second) == len(first) and not old & new


def test_no_question_has_nothing_to_work_out():
    topics = ["electrochemistry", "probability", "coordinate_geometry"]
    for seed in range(15):
        names = worksheets.choose(topics, "", 40, random.Random(seed))
        assert not [name for name in names if trivial(load(name))]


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
    refused = client.post(f"{URL}/1/follow-up", json={})
    assert refused.status_code == 409 and "First mark" in refused.json()["detail"]

    marks = _post(client, "/1/marks", wrong=[5, 5], skipped=[2])["marks"]
    assert marks == {"wrong": [5], "skipped": [2], "reasons": {}}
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
        again = worksheets.choose_again(_lost(first), first, random.Random(5))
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
    (saved,) = data["sheets"]
    keys = ("number", "made", "topics", "questions", "level", "follows")
    older = {key: saved[key] for key in keys}
    # The file of version 1.3, which knew only one student and right or wrong.
    path.write_text(json.dumps({"last": 1, "sheets": [{**older, "wrong": [2]}]}))
    opened = client.get(f"{URL}/1").json()
    assert opened["questions"] == sheet["questions"]
    assert opened["student"] == "A"
    assert opened["marks"] == {"wrong": [2], "skipped": [], "reasons": {}}
    path.write_text(json.dumps({"last": 1, "sheets": [{**older, "wrong": None}]}))
    assert client.get(f"{URL}/1").json()["marks"] is None
    assert _post(client, topics=["optics"], count=1)["number"] == 2


def test_a_file_of_a_later_version_still_opens(client, tmp_path):
    _post(client, topics=["optics"], count=3)
    _post(client, "/1/marks", wrong=[1])
    path = tmp_path / "worksheets.json"
    data = json.loads(path.read_text())
    data["new"] = data["sheets"][0]["new"] = data["sheets"][0]["marks"]["A"]["new"] = 1
    path.write_text(json.dumps(data))
    assert client.get(f"{URL}/1").json()["marks"]["wrong"] == [1]


def test_all_right_needs_no_follow_up(client):
    _post(client, topics=["optics"], count=3)
    assert _post(client, "/1/marks", wrong=[])["marks"]["wrong"] == []
    assert client.post(f"{URL}/1/follow-up", json={}).status_code == 409


def test_a_follow_up_never_grows_beyond_one_sheet():
    names = [f"{kind}.1" for kind in kinds()][: worksheets.MOST_QUESTIONS]
    for wrong in (names, names[:15], names[:1]):
        for reason in ("", *results.REASONS):
            again = worksheets.choose_again(_lost(wrong, reason))
            assert len(wrong) <= len(again) <= worksheets.MOST_QUESTIONS
            assert set(_types(wrong)) <= set(_types(again))


def _weak(client, student="A"):
    return client.get(URL, params={"student": student}).json()["weak"]


def test_marked_sheets_show_what_to_teach_next(client):
    sheet = _post(client, topics=["kinematics", "optics"], count=8)
    assert not _weak(client)  # not marked yet
    optics = [q["number"] for q in sheet["questions"] if q["topic"] == "optics"]
    _post(client, "/1/marks", wrong=optics[:3])
    (weak,) = _weak(client)
    first_wrong = sheet["questions"][optics[0] - 1]
    assert weak == {
        "chapter": "optics",
        "name": "Ray and wave optics",
        "right": 1,
        "answered": 4,
        "lostInTests": 0,
        "hasQuestions": True,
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
    assert client.post(f"{URL}/weak", json={}).status_code == 409


def test_a_few_answers_say_little_about_a_chapter(client):
    _post(client, topics=["optics"], count=2)
    _post(client, "/1/marks", wrong=[1, 2])
    assert not _weak(client)


def _marked(number, topic, wrong, count=4, level="", **more):
    names = worksheets.choose([topic], level, count, random.Random(6))
    marks = {"A": Marks(wrong=wrong, when=f"2026-12-{number:02}", **more)}
    return Worksheet(number, "2026-12-01", [topic], names, marks=marks)


def _chapters(*papers, **more):
    sheets = [paper for paper in papers if isinstance(paper, Worksheet)]
    tests = [paper for paper in papers if isinstance(paper, Test)]
    return [w.chapter for w in results.weak_chapters(sheets, tests, "A", **more)]


def test_the_chapters_where_most_was_lost_come_first():
    sheets = [
        _marked(5, "optics", [1, 2]),
        _marked(4, "vectors", [1, 2, 3, 4]),
        _marked(3, "kinematics", [1, 2, 3]),
        _marked(2, "integrals", [1, 3, 4]),
        _marked(1, "probability", []),
    ]
    sheets[0].questions.append("a_type_of_an_older_version.1")
    weak = results.weak_chapters(sheets, [], "A")
    assert [w.chapter for w in weak] == ["vectors", "kinematics", "integrals", "optics"]
    assert [w.right for w in weak] == [0, 1, 1, 2]


def test_a_long_sheet_that_went_badly_is_never_overlooked():
    # Two types of ten each, and the first three of each right: 6 of 20.
    names = [f"p_workfric.{n}" for n in range(10)] + [
        f"p_spring.{n}" for n in range(10)
    ]
    wrong = [*range(4, 11), *range(14, 21)]
    marks = {"A": Marks(wrong=wrong, when="2026-12-27")}
    sheet = Worksheet(1, "2026-12-27", ["work_energy"], names, marks=marks)
    (weak,) = results.weak_chapters([sheet], [], "A")
    assert (weak.chapter, weak.right, weak.answered) == ("work_energy", 6, 20)


def test_the_newest_sheet_counts_and_not_the_one_with_the_highest_number():
    bad, good = _marked(9, "vectors", [1, 2, 3, 4]), _marked(2, "vectors", [])
    good.questions = [f"{name}1" for name in bad.questions]
    assert _chapters(bad, good) == ["vectors"]
    good.marks["A"].when = "2026-12-20"  # done late
    good.questions *= 3
    assert _chapters(bad, good) == []


# -- students ---------------------------------------------------------------


def test_students_are_kept_apart(client):
    _post(client, topics=["optics"], count=4)
    assert _post(client, "/students") == {"student": "B"}
    _post(client, "/1/marks", student="A", wrong=[1, 2, 3, 4])
    _post(client, "/1/marks", student="B", wrong=[])
    assert [w["chapter"] for w in _weak(client, "A")] == ["optics"]
    assert _weak(client, "B") == []
    (line,) = client.get(URL, params={"student": "B"}).json()["worksheets"]
    assert line["student"] == "B" and line["marks"]["wrong"] == []
    assert line["madeFor"] == "A" and line["markedFor"] == ["A", "B"]
    # The next sheet is for the one it was asked for.
    assert _post(client, "/weak", student="A")["madeFor"] == "A"
    refused = client.post(f"{URL}/weak", json={"student": "B"})
    assert refused.status_code == 409
    assert client.get(f"{URL}/1").json()["student"] == "A"


def test_a_removed_student_leaves_nothing_but_the_papers(client, tmp_path):
    _post(client, "/students")
    _post(client, topics=["optics"], count=4, student="B")
    _post(client, "/1/marks", student="B", wrong=[1, 2, 3])
    _post(client, "/tests", student="B", name="Mock", count=5, wrong=[1])
    _post(client, "/taught", student="B", chapter="optics")
    assert client.delete(f"{URL}/students/B").json() == {"removed": True}
    assert client.delete(f"{URL}/students/B").json() == {"removed": False}
    assert '"B"' not in (tmp_path / "worksheets.json").read_text()
    whole = client.get(URL, params={"student": "B"}).json()
    assert whole["students"] == ["A"] and whole["student"] == "A"
    assert len(whole["worksheets"]) == 1 and not whole["tests"]
    # Paper of the removed student may still be around, so the letter is not reused.
    assert _post(client, "/students") == {"student": "C"}
    for path in ("", "/weak", "/1/marks", "/1/follow-up", "/taught"):
        body = {"student": "B", "topics": ["optics"], "wrong": [], "chapter": "optics"}
        assert client.post(URL + path, json=body).status_code == 404, path


def test_there_is_always_a_student(client):
    client.delete(f"{URL}/students/A")
    assert client.get(URL).json()["students"] == ["B"]


def test_letters_go_on_after_z():
    codes = [worksheets._letter(n) for n in (1, 26, 27, 28, 53)]
    assert codes == ["A", "Z", "AA", "AB", "BA"]


# -- tests from elsewhere ---------------------------------------------------

MOCK = {
    "name": "Mock 1",
    "count": 75,
    "wrong": [3, 30, 31],
    "skipped": [40],
    "reasons": {"3": "calculation", "30": "concept", "40": "time"},
    "chapters": {"3": "optics", "30": "chemical_bonding", "31": "chemical_bonding"},
}


def test_every_unit_of_the_official_syllabus_has_a_chapter(client):
    units = Counter()
    for subject in SUBJECTS:
        found = [c for c in syllabus.chapters().values() if c.subject == subject]
        numbers = {c.unit for c in found if not c.advanced_only}
        assert numbers == set(range(1, max(numbers) + 1))
        units[subject] = len(numbers)
    assert units == {"physics": 20, "chemistry": 20, "mathematics": 14}
    assert set(CHAPTERS) <= set(syllabus.chapters())
    shown = client.get(f"{URL}/chapters").json()
    assert len({c["name"] for c in shown}) == len(shown) == len(syllabus.chapters())


def test_a_test_from_elsewhere_shows_what_to_teach_next(client):
    test = _post(client, "/tests", **MOCK)
    assert test["number"] == 1 and test["exam"] == "main" and test["made"]
    assert test["marks"]["skipped"] == [40]
    # One slip in optics is no weak chapter, and question 40 has no chapter.
    (weak,) = _weak(client)
    assert weak["name"] == "Chemical bonding" and weak["lostInTests"] == 2
    assert weak["answered"] == 0 and not weak["hasQuestions"] and weak["example"] == ""
    whole = client.get(URL).json()
    assert whole["tests"] == [test]
    assert whole["why"] == {"calculation": 1, "concept": 1, "time": 1}
    # Only the chapter with questions of the app's own is on the next sheet.
    sheet = _post(client, "/tests/1/follow-up")
    assert {q["topic"] for q in sheet["questions"]} == {"optics"}
    assert len(sheet["questions"]) == 3 and sheet["follows"] is None
    refused = client.post(f"{URL}/weak", json={})
    assert refused.status_code == 409 and "question bank" in refused.json()["detail"]


def test_a_test_can_be_corrected_and_removed(client):
    first = _post(client, "/tests", **MOCK)
    changed = {**MOCK, "wrong": [3], "skipped": [], "name": " Mock 2 "}
    answer = client.put(f"{URL}/tests/1", json=changed).json()
    assert answer["name"] == "Mock 2" and answer["made"] == first["made"]
    assert answer["chapters"] == {"3": "optics"}
    assert answer["marks"]["reasons"] == {"3": "calculation"}
    assert client.get(f"{URL}/tests/1").json() == answer
    assert client.put(f"{URL}/tests/9", json=changed).status_code == 404
    assert client.put(f"{URL}/tests/0", json=changed).status_code == 404
    assert client.delete(f"{URL}/tests/1").json() == {"removed": True}
    assert client.get(f"{URL}/tests/1").status_code == 404
    assert _post(client, "/tests", **MOCK)["number"] == 2


@pytest.mark.parametrize(
    "wrong_part",
    [
        {"wrong": [76]},
        {"wrong": [40]},  # also skipped
        {"reasons": {"3": "lazy"}},
        {"name": ""},
        {"count": 0},
    ],
)
def test_a_test_that_makes_no_sense_is_refused(client, wrong_part):
    response = client.post(f"{URL}/tests", json={**MOCK, **wrong_part})
    assert response.status_code == 422


def _exam(day, lost, reason=""):
    numbers = range(1, len(lost) + 1)
    marks = Marks(
        wrong=list(numbers),
        reasons={str(n): reason for n in numbers if reason},
        when=f"2026-12-{day:02}",
    )
    chapters = {str(n): chapter for n, chapter in zip(numbers, lost, strict=True)}
    return Test(day, "2026-12-01", "A", "Mock", "main", 75, marks, chapters)


def test_not_knowing_the_method_once_makes_a_chapter_weak_but_a_slip_does_not():
    assert _chapters(_exam(1, ["gravitation"], "calculation")) == []
    assert _chapters(_exam(1, ["gravitation"], "concept")) == ["gravitation"]
    assert _chapters(_exam(1, ["gravitation"] * 2)) == ["gravitation"]


def test_a_good_sheet_after_the_test_shows_that_the_chapter_goes_well_now():
    exam = _exam(10, ["vectors"] * 3)
    assert _chapters(exam, _marked(9, "vectors", [])) == ["vectors"]
    assert _chapters(exam, _marked(11, "vectors", [])) == []


def test_only_the_newest_tests_count():
    old, new = _exam(1, ["gravitation"] * 3), [_exam(n, []) for n in (2, 3, 4)]
    assert _chapters(old, *new[:2]) == ["gravitation"]
    assert _chapters(old, *new) == []


def test_what_was_taught_again_leaves_the_list_until_it_goes_badly_again(client):
    _post(client, topics=["optics"], count=4)
    _post(client, "/1/marks", wrong=[1, 2, 3, 4])
    _post(client, "/tests", **MOCK)
    chapters = {weak["chapter"] for weak in _weak(client)}
    assert chapters == {"optics", "chemical_bonding"}
    for chapter in chapters:
        assert _post(client, "/taught", chapter=chapter) == {"taught": True}
    assert _weak(client) == []
    _post(client, "/taught", chapter="optics", taught=False)
    assert [weak["chapter"] for weak in _weak(client)] == ["optics"]
    _post(client, "/taught", chapter="optics")
    # Correcting old marks is no news about the student, but a new sheet is.
    _post(client, "/1/marks", wrong=[1, 2, 3])
    assert _weak(client) == []
    second = _post(client, topics=["optics"], count=4)
    _post(client, f"/{second['number']}/marks", wrong=[1, 2, 3])
    assert [weak["chapter"] for weak in _weak(client)] == ["optics"]
    assert client.post(f"{URL}/taught", json={"chapter": "x"}).status_code == 404


# -- the reason decides what comes next -------------------------------------


@pytest.mark.parametrize("reason", ["", "calculation", "time"])
def test_a_slip_is_practised_with_the_same_type(reason):
    assert _types(worksheets.choose_again(_lost(["p_proj.1"], reason))) == {"p_proj": 3}


def test_who_does_not_know_the_method_gets_easier_types_as_well():
    found = _types(worksheets.choose_again(_lost(["p_proj.1"], "concept")))
    assert found["p_proj"] == 2 and sum(found.values()) == 4
    level = ["easy", "medium", "hard"].index
    for name in found:
        assert kinds()[name].topic == "kinematics"
        assert level(kinds()[name].level) <= level(kinds()["p_proj"].level)


def test_who_misreads_has_to_tell_types_apart():
    found = _types(worksheets.choose_again(_lost(["p_proj.1"], "misread")))
    assert found["p_proj"] == 1 and len(found) == 3


def test_the_most_serious_reason_decides():
    lost = _lost(["p_proj.1"], "calculation") + _lost(["p_proj.2"], "concept")
    assert _types(worksheets.choose_again(lost))["p_proj"] == 2


def test_a_chapter_lost_in_a_test_starts_with_the_easiest_types():
    names = worksheets.choose_again([Loss("trigonometry", reason="concept")])
    assert len(names) == 3 and set(_topics(names)) == {"trigonometry"}
    assert worksheets.choose_again([Loss("gravitation")]) == []


def test_the_paper_has_a_time_when_time_was_the_trouble(client):
    _post(client, topics=["kinematics"], count=6)
    reasons = {"1": "time", "2": "calculation"}
    _post(client, "/1/marks", wrong=[2], skipped=[1], reasons=reasons)
    sheet = _post(client, "/1/follow-up")
    assert sheet["minutes"] == 5 * -(-sheet["count"] * 2.4 // 5)
    slips = _lost(["p_proj.1"] * 3, "calculation") + _lost(["p_proj.2"], "time")
    assert worksheets.minutes_for(slips, 10) is None
    assert worksheets.minutes_for(slips[3:], 10) == 25


def test_questions_that_need_tables_are_known(client):
    sheet = _post(client, topics=["optics", "vectors"], count=30)
    needs = {q["type"] for q in sheet["questions"] if q["tables"]}
    assert needs == {"p_snell", "m_angle"}


def test_old_sheets_lose_only_their_printed_text(tmp_path, monkeypatch):
    monkeypatch.setattr(worksheets, "KEPT_PRINTED", 1)
    monkeypatch.setattr(worksheets, "KEPT", 2)
    book = worksheets.Worksheets(tmp_path / "worksheets.json")
    for number in range(1, 4):
        book.add(["p_proj.1"], date(2026, 12, 27), topics=["optics"], printed=[{}])
        book.mark(number, "A", Marks(wrong=[1]))
    sheets = book.book().sheets
    assert [(s.number, s.printed) for s in sheets] == [(3, [{}]), (2, [])]
    assert all(s.marks["A"].wrong == [1] for s in sheets)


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
    # Nothing in the file could name a learner: the app gives out the letters.
    data = json.loads((tmp_path / "worksheets.json").read_text())
    assert data["students"] == ["A"]
    (sheet,) = data["sheets"]
    assert sheet["student"] == "A" and list(sheet["marks"]) == ["A"]
    refused = client.post(URL, json={"topics": ["optics"], "student": "a name"})
    assert refused.status_code == 422


def test_other_websites_cannot_make_sheets(client):
    response = client.post(
        URL, json={"topics": ["optics"]}, headers={"Origin": "https://evil.example"}
    )
    assert response.status_code == 403
