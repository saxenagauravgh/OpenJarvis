"""Reference notes are selected per question and kept within the prompt budget."""

import pytest

from openjarvis.server import tutor_knowledge as tk

SUBJECTS = ("physics", "chemistry", "mathematics")


@pytest.fixture
def notes_dir(tmp_path):
    (tmp_path / "physics.md").write_text(
        "# Physics\n\n## Friction\nLevel: 11\n"
        "Keywords: friction, static friction, rough incline\nSTATIC-NOTE\n\n"
        "## Ray optics\nKeywords: lens, mirror, refraction\nOPTICS-NOTE\n",
        encoding="utf-8",
    )
    (tmp_path / "pedagogy.md").write_text(
        "# Pedagogy\n\n## Core method\nCORE-NOTE\n\n"
        "## Hint ladder\nKeywords: hint, stuck\nHINT-NOTE\n",
        encoding="utf-8",
    )
    return tmp_path


def test_matching_topic_and_method_are_selected(notes_dir):
    notes = tk.select_notes(
        ["I am stuck on a block on a rough incline with friction"], notes_dir
    )
    assert "CORE-NOTE" in notes and "STATIC-NOTE" in notes and "HINT-NOTE" in notes
    assert "OPTICS-NOTE" not in notes
    assert "Keywords:" not in notes


def test_follow_up_keeps_the_earlier_topic(notes_dir):
    notes = tk.select_notes(["Explain lenses", "now do step 3"], notes_dir)
    assert "OPTICS-NOTE" in notes


def test_unrelated_question_gets_only_the_core_method(notes_dir):
    notes = tk.select_notes(["hello there"], notes_dir)
    assert "CORE-NOTE" in notes
    assert "STATIC-NOTE" not in notes and "HINT-NOTE" not in notes


def test_missing_files_add_nothing(tmp_path):
    assert tk.select_notes(["friction"], tmp_path / "absent") == ""


@pytest.mark.parametrize("name", [*SUBJECTS, "pedagogy"])
def test_shipped_notes_are_well_formed(name):
    sections = [s for s in tk.load_sections() if s.subject == name]
    assert len(sections) >= 10
    for section in sections:
        assert section.body, section.title
        assert len(section.body) <= 2000, section.title
        if section.title != tk.CORE_TITLE:
            assert section.keywords, section.title


@pytest.mark.parametrize(
    ("question", "subject"),
    [
        ("A block slides on a rough surface. Find the friction force.", "physics"),
        ("How do I find the limiting reagent using the mole concept?", "chemistry"),
        ("Evaluate this definite integral and find the area.", "mathematics"),
    ],
)
def test_shipped_notes_match_typical_questions(question, subject):
    notes = tk.select_notes([question])
    assert f"### {subject.title()}:" in notes
    assert "### Pedagogy: Core method" in notes
    assert len(notes) <= tk.MAX_NOTES_CHARS + 600


def test_uploaded_material_is_found_only_when_relevant(tmp_path):
    from openjarvis.connectors.store import KnowledgeStore

    db = tmp_path / "knowledge.db"
    store = KnowledgeStore(db_path=db)
    store.store(
        "Lenz's law: the induced current opposes the change in magnetic flux.",
        source="upload",
        doc_type="pdf",
        doc_id="d1",
        title="Class 12 EMI notes",
    )
    store.store(
        "Private message about magnetic flux and induced current.",
        source="gmail",
        doc_type="email",
        doc_id="d2",
        title="Inbox",
    )
    store.close()

    found = tk.uploaded_excerpts("Why does induced current oppose the flux?", db)
    assert "Class 12 EMI notes" in found and "Lenz" in found
    assert "Private message" not in found  # only uploads are searched
    assert tk.uploaded_excerpts("Balance this redox equation", db) == ""
    assert tk.uploaded_excerpts("hi", db) == ""


def test_no_database_means_no_excerpts(tmp_path):
    missing = tmp_path / "knowledge.db"
    assert tk.uploaded_excerpts("induced current flux", missing) == ""
    assert not missing.exists()


def _library(tmp_path):
    from openjarvis.connectors.store import KnowledgeStore

    db = tmp_path / "knowledge.db"
    store = KnowledgeStore(db_path=db)
    files = [
        ("d1", "jess404.pdf", ["Political parties contest elections."]),
        (
            "d2",
            "Magnetic_effects_class10_notes.pdf",
            ["A current makes a magnetic field.", "Fleming's left hand rule."],
        ),
    ]
    for doc_id, title, chunks in files:
        for index, chunk in enumerate(chunks):
            store.store(
                chunk,
                source="upload",
                doc_type="pdf",
                doc_id=doc_id,
                title=title,
                chunk_index=index,
            )
    store.close()
    return db


@pytest.mark.parametrize(
    "question",
    [
        "can you read my uploaded file?",
        "summarise my notes",
        "meri file samjhao",
        "मेरी अपलोड की हुई फाइल पढ़ो",
    ],
)
def test_asking_about_an_upload_gives_the_newest_file(tmp_path, question):
    found = tk.study_material([question], _library(tmp_path))
    assert "never say you cannot access" in found
    assert "current makes a magnetic field" in found and "left hand rule" in found
    assert "contest elections" not in found


def test_a_named_file_is_given_even_in_a_follow_up(tmp_path):
    db = _library(tmp_path)
    for questions in (["Summarise jess404"], ["Open jess404.pdf", "go on then"]):
        found = tk.study_material(questions, db)
        assert "contest elections" in found and "magnetic field" not in found


def test_other_questions_only_list_the_files(tmp_path):
    found = tk.study_material(["Balance this redox equation"], _library(tmp_path))
    assert "- jess404.pdf" in found and "contest elections" not in found
    spring = "A mass attached to a spring"
    assert "### From:" not in tk.study_material([spring], _library(tmp_path))


def test_long_files_are_cut_and_say_so(tmp_path, monkeypatch):
    monkeypatch.setattr(tk, "MAX_DOCUMENT_CHARS", 20)
    found = tk.study_material(["read my notes"], _library(tmp_path))
    assert "Only the beginning" in found and "left hand rule" not in found


@pytest.mark.parametrize(
    ("question", "subject"),
    [
        ("घर्षण बल क्या है?", "physics"),
        ("dwighat samikaran kaise hal karein", "mathematics"),
        ("ऑक्सीकरण और अपचयन समझाइए", "chemistry"),
    ],
)
def test_hindi_and_hinglish_questions_get_notes_too(question, subject):
    assert tk.detect_subjects([question])[0] == subject
    assert f"### {subject.title()}:" in tk.select_notes([question])


def test_nothing_uploaded_adds_nothing(tmp_path):
    assert tk.study_material(["my notes"], tmp_path / "knowledge.db") == ""


@pytest.mark.parametrize(
    "question",
    [
        "Make 20 MCQ on Complex Numbers with answer key",
        "Make a DPP on gravitation",
        "Plan a 60 minute class on Rotational Motion",
    ],
)
def test_a_teacher_who_wants_material_is_not_quizzed(question):
    notes = tk.select_notes([question])
    assert "Helping a teacher plan a lesson" in notes
    assert "Quizzing the learner" not in notes
