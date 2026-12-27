"""What Jarvis may offer to do with files and folders, and what it finds."""

# The fixtures are shared with the tutor route tests by importing them.
# ruff: noqa: F811

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("google.genai")

from openjarvis.server import (  # noqa: E402
    assistants,
    saved_files,
    study_folder,
    tutor_actions,
)
from tests.server.test_tutor_routes import (  # noqa: E402, F401
    LITE,
    app,
    ask,
    chunk,
    client,
    gemini,
    names,
    ollama,
)
from tests.server.test_tutor_search import Scripted, declared  # noqa: E402

LONG = "# Laws of motion\n" + "Force is mass times acceleration. " * 10


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    place = (tmp_path / "home").resolve()
    for folder in (
        "Downloads/Textbooks/Physics",
        "Downloads/Pictures of us",
        "Downloads/.hidden/Textbook",
        "Documents/Old textbooks 2019",
        "Desktop",
    ):
        (place / folder).mkdir(parents=True)
    monkeypatch.setattr(study_folder, "_home", lambda: place)
    monkeypatch.setattr(study_folder, "DEFAULT_CONFIG_DIR", tmp_path / "config")
    monkeypatch.setattr(saved_files, "DEFAULT_CONFIG_DIR", tmp_path / "config")
    return place


def folder(name: str, inside: str = "Downloads", **more: str) -> tutor_actions.Proposal:
    args = {"folder": name, "inside": inside, **more}
    return tutor_actions.propose_folder(args)


# -- finding what was meant --------------------------------------------------


@pytest.mark.parametrize(
    "said",
    ["Textbooks", "tecbook", "the Textbook folder", "my text books", "Text-Book"],
)
def test_a_misheard_name_finds_the_folder(home, said):
    offer = folder(said)
    assert offer.action is not None
    assert offer.action["value"] == str(home / "Downloads" / "Textbooks")
    assert offer.action["label"] == "Downloads/Textbooks"
    assert "Press Apply" in offer.spoken


@pytest.mark.parametrize(
    ("said", "found"),
    [
        ("Downloads/Textbooks", "Downloads/Textbooks"),
        ("downloads/textbooks", "Downloads/Textbooks"),
        ("Textbooks/Physics", "Downloads/Textbooks/Physics"),
        ("Textbooks in Downloads", "Downloads/Textbooks"),
        ("Textbooks in my downloads folder", "Downloads/Textbooks"),
        ("tecbook downloads mein", "Downloads/Textbooks"),
        ("Downloads > Textbooks", "Downloads/Textbooks"),
    ],
)
def test_a_folder_is_found_by_the_way_it_is_said(said, found):
    label = folder(said, "unknown").action["label"]
    # Only a Mac says how the letters are on the disk.
    assert label.casefold() == found.casefold()


def test_the_nearest_name_wins_and_others_are_named(home):
    offer = folder("Textbooks", "unknown")
    assert offer.action["label"] == "Downloads/Textbooks"
    assert "Documents/Old textbooks 2019" in offer.spoken


def test_nothing_alike_is_said_and_nothing_is_offered():
    offer = folder("Chemistry", "Desktop")
    assert offer.action is None
    assert "could not find" in offer.spoken and "Follow a folder" in offer.spoken


@pytest.mark.parametrize("said", ["Downloads", "my Downloads folder", "~", "/etc", "/"])
def test_folders_with_private_papers_are_not_offered(said):
    assert folder(said, "unknown").action is None


def test_hidden_folders_and_links_are_not_found(home):
    (home / "Desktop" / "Zoology").symlink_to(home / "Downloads")
    assert folder("Zoology", "Desktop").action is None
    found = tutor_actions.find("Textbook", ["Downloads"]).folders
    assert all(".hidden" not in str(path) for path in found)


def test_a_place_macos_keeps_closed_is_explained(home, monkeypatch):
    def closed(place):
        raise PermissionError
        yield

    monkeypatch.setattr(tutor_actions, "_folders", closed)
    offer = folder("Textbooks")
    assert offer.action is None and "Files and Folders" in offer.spoken


# -- for whom ----------------------------------------------------------------


@pytest.fixture
def coach(monkeypatch):
    item = assistants.Assistant(id="iit-coach", name="IIT Coach", description="")
    tutor = assistants.get(assistants.BUILTIN_ID)
    monkeypatch.setattr(assistants, "list_all", lambda: [tutor, item])
    return item


def test_the_folder_goes_to_the_assistant_that_was_named(coach):
    offer = folder("Textbooks", assistant="IIT Coach")
    assert offer.action["assistant"] == "iit-coach"
    assert "IIT Coach" in offer.spoken
    assert folder("Textbooks", assistant="Biology").action is None
    declared_names = tutor_actions.declarations(coach)[1]["parameters"]["properties"]
    assert declared_names["assistant"]["enum"][0] == "IIT Coach"


def test_the_tutor_is_the_default_and_an_old_folder_is_named(home):
    study_folder._store(
        "upload", {"path": str(home / "Documents/JEE"), "files": {}, "checked": ""}
    )
    offer = folder("Textbooks")
    assert offer.action["assistant"] == ""
    assert offer.action["replaces"] == "Documents/JEE"
    assert offer.action["previous"] == str(home / "Documents/JEE")
    study_folder._store(
        "upload", {"path": str(home / "Downloads/Textbooks"), "files": {}}
    )
    again = folder("Textbooks")
    assert again.action is None and "already" in again.spoken


# -- in the chat -------------------------------------------------------------


def call(name: str, args: dict, text: str = ""):
    from google.genai import types

    response = chunk(finish="STOP", usage=(5, 1))
    parts = [types.Part(text=text)] if text else []
    parts.append(types.Part(function_call=types.FunctionCall(name=name, args=args)))
    response.candidates[0].content = types.Content(role="model", parts=parts)
    return response


SAVE = tutor_actions.SAVE_TOOL
EARLIER = [
    {"role": "user", "content": "Explain the laws of motion"},
    {"role": "assistant", "content": LONG},
    {"role": "user", "content": "Save this in my textbook folder"},
]


def of(events, name):
    return [data for kind, data in events if kind == name]


def said(events):
    return "".join(data["text"] for data in of(events, "delta"))


def test_an_earlier_answer_is_offered_in_the_named_folder(client, gemini, home):
    args = {"what": "previous_answer", "folder": "textbook", "inside": "Downloads"}
    gemini.scripts[LITE] = [call(SAVE, args)]
    events = ask(client, model=LITE, messages=EARLIER)
    [action] = of(events, "action")
    assert action["setting"] == "save_answer" and action["value"] == "previous"
    assert action["path"] == str(home / "Downloads" / "Textbooks")
    assert "Press Save" in said(events)
    assert len(gemini.calls) == 1


def test_a_new_answer_is_offered_once_it_is_written(client, gemini):
    gemini.scripts[LITE] = [call(SAVE, {"what": "this_answer"}, LONG)]
    events = ask(client, model=LITE)
    assert [kind for kind, _ in events][-2:] == ["action", "done"]
    assert of(events, "action")[0]["value"] == "this"
    # Whatever is said here would be in the file.
    assert said(events) == LONG


def test_a_call_before_any_text_makes_it_write_first(client, gemini):
    gemini.scripts[LITE] = Scripted(
        [call(SAVE, {"what": "this_answer"})], [chunk(LONG, finish="STOP")]
    )
    events = ask(client, model=LITE)
    first, second = gemini.calls
    assert SAVE in declared(first) and SAVE not in declared(second)
    assert "will be saved" in str(second["config"].system_instruction)
    assert said(events) == LONG
    assert of(events, "action")[0]["value"] == "this"


def test_a_short_answer_is_still_the_one_to_save(client, gemini):
    short = "Kinetic energy is $\\frac12 mv^2$."
    gemini.scripts[LITE] = [call(SAVE, {"what": "this_answer"}, short)]
    events = ask(client, model=LITE, messages=EARLIER)
    assert of(events, "action")[0]["value"] == "this"


def test_a_model_that_never_writes_is_not_asked_for_ever(client, gemini):
    gemini.scripts[LITE] = [call(SAVE, {"what": "this_answer"})]
    events = ask(client, model=LITE)
    assert len(gemini.calls) <= 4
    assert events[-1][0] == "error" and not of(events, "action")


def test_the_offer_survives_a_change_of_model(client, gemini):
    from tests.server.test_tutor_routes import MODEL, api_error

    failing = Scripted([call(SAVE, {"what": "this_answer"})], [api_error(503)])
    gemini.scripts[MODEL] = failing
    gemini.scripts[LITE] = [chunk(LONG, finish="STOP")]
    events = ask(client)
    assert said(events) == LONG
    assert of(events, "action")[0]["value"] == "this"


@pytest.mark.parametrize("mode", [{"webSearch": "always"}, {"team": True}])
def test_a_request_to_save_is_not_searched_or_given_to_experts(client, gemini, mode):
    gemini.scripts[LITE] = [call(SAVE, {"what": "previous_answer"})]
    events = ask(client, model=LITE, messages=EARLIER, **mode)
    assert not of(events, "searching") and not of(events, "team")
    assert of(events, "action")[0]["value"] == "previous"


def test_a_folder_that_is_missing_is_said_on_the_card(client, gemini):
    args = {"what": "this_answer", "folder": "Chemistry", "inside": "Documents"}
    gemini.scripts[LITE] = [call(SAVE, args, LONG)]
    [action] = of(ask(client, model=LITE), "action")
    assert action["label"] == "Documents/Jarvis"
    assert "could not find" in action["note"]
    assert said(ask(client, model=LITE)) == LONG


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("Save this as a PDF", True),
        ("isko pdf mein save karo", True),
        ("इसे सेव करो", True),
        ("Add the Tecbook folder in Downloads to your IIT agent", True),
        ("Write notes on optics and save as a PDF", False),
        ("What is torque?", False),
        ("Save this in Word", True),
        ("isko word file mein do", True),
        ("इसे वर्ड में दो", True),
        ("Make this a docx", True),
        ("What does this word mean?", False),
        ("इस वर्ड का मतलब क्या है?", False),
        ("Explain this in words", False),
        ("How does a magnet save data on a disk?", False),
    ],
)
def test_requests_about_files_are_told_from_questions(typed, expected):
    assert tutor_actions.only_about_files(typed) is expected


@pytest.mark.parametrize(
    ("asked", "kind"),
    [("word", "word"), ("pdf", "pdf"), ("excel", "pdf"), (None, "pdf")],
)
def test_the_offer_names_the_kind_of_file(home, asked, kind):
    offer = tutor_actions.propose_save({"kind": asked}, this=False)
    assert offer.action["kind"] == kind
    assert f"Press Save as {'Word' if kind == 'word' else 'PDF'} to" in offer.spoken


def test_only_saying_sure_saves_the_answer_before(client, gemini):
    gemini.scripts[LITE] = [call(SAVE, {"what": "this_answer"}, "Sure!")]
    events = ask(client, model=LITE, messages=EARLIER)
    assert of(events, "action")[0]["value"] == "previous"


def test_a_folder_is_only_offered(client, gemini, home):
    args = {"folder": "tecbook", "inside": "Downloads"}
    gemini.scripts[LITE] = [call(tutor_actions.FOLDER_TOOL, args)]
    events = ask(client, model=LITE)
    [action] = of(events, "action")
    assert action["label"] == "Downloads/Textbooks"
    assert study_folder.path_of("upload") == ""
