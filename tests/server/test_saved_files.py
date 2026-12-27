"""Files that are saved in the user's folder: only new ones, as PDF or Word."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from openjarvis.server import saved_files, study_folder  # noqa: E402

PDF = b"%PDF-1.4 text %%EOF"


@pytest.fixture
def home(tmp_path, monkeypatch):
    place = (tmp_path / "home").resolve()
    (place / "Documents").mkdir(parents=True)
    monkeypatch.setattr(study_folder, "_home", lambda: place)
    monkeypatch.setattr(saved_files, "DEFAULT_CONFIG_DIR", tmp_path / "config")
    return place


@pytest.fixture
def client(home):
    app = FastAPI()
    app.include_router(saved_files.router)
    return TestClient(app)


def save(client, title="Laws of motion", data=PDF, folder=""):
    files = {"file": ("page.pdf", data, "application/pdf")}
    form = {"title": title, "folder": str(folder)}
    return client.post("/v1/saved-files", data=form, files=files)


def test_the_first_file_goes_to_a_folder_of_its_own(client, home):
    assert client.get("/v1/saved-files").json() == {"folder": "Documents/Jarvis"}
    assert not (home / "Documents" / "Jarvis").exists()
    answer = save(client).json()
    assert answer == {"name": "Laws of motion.pdf", "folder": "Documents/Jarvis"}
    assert (home / "Documents/Jarvis/Laws of motion.pdf").read_bytes() == PDF


def test_a_file_that_is_there_is_never_replaced(client, home):
    save(client)
    assert save(client, data=PDF + b"2").json()["name"] == "Laws of motion (2).pdf"
    folder = home / "Documents" / "Jarvis"
    assert (folder / "Laws of motion.pdf").read_bytes() == PDF


def test_a_link_with_that_name_is_not_written_through(client, home):
    folder = home / "Documents" / "Jarvis"
    folder.mkdir()
    (folder / "Laws of motion.pdf").symlink_to(home / "elsewhere")
    assert save(client).json()["name"] == "Laws of motion (2).pdf"
    assert not (home / "elsewhere").exists()


def test_a_chosen_folder_is_used_from_then_on(client, home):
    (home / "Downloads" / "Textbooks").mkdir(parents=True)
    chosen = client.post(
        "/v1/saved-files/folder", json={"path": str(home / "Downloads/Textbooks")}
    )
    assert chosen.json() == {"folder": "Downloads/Textbooks"}
    assert save(client).json()["folder"] == "Downloads/Textbooks"


def test_a_named_folder_is_for_this_file_only(client, home):
    folder = home / "Downloads" / "Textbooks"
    folder.mkdir(parents=True)
    assert save(client, folder=folder).json()["folder"] == "Downloads/Textbooks"
    assert save(client).json()["folder"] == "Documents/Jarvis"
    usual = home / "Documents" / "Jarvis"
    assert save(client, folder=usual).json()["name"] == "Laws of motion (2).pdf"
    assert save(client, folder=home / ".ssh").status_code == 409


@pytest.mark.skipif(sys.platform != "darwin", reason="only a Mac ignores the case")
def test_capital_letters_do_not_open_a_private_folder(client, home):
    (home / "Library" / "Mail").mkdir(parents=True)
    (home / "Documents" / "JEE").mkdir()
    for path in ("library", "library/Mail", "LIBRARY/mail"):
        with pytest.raises(study_folder.FolderError):
            study_folder.usable(str(home / path), for_saving=True)
    asked = home / "documents" / "jee"
    assert study_folder.usable(str(asked)) == home / "Documents" / "JEE"


def test_half_a_file_is_not_left_behind(home, monkeypatch):
    class Full:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def write(self, _):
            raise OSError(28, "No space left on device")

    def full(path, mode):
        Path(path).touch(exist_ok=False)
        return Full()

    monkeypatch.setattr(saved_files, "open", full, raising=False)
    with pytest.raises(OSError):
        saved_files.write_new(home, "Laws", PDF)
    assert not list(home.glob("*.pdf"))


@pytest.mark.parametrize("path", ["", ".ssh", "Library", "missing"])
def test_private_and_missing_folders_are_refused(client, home, path):
    for name in (".ssh", "Library"):
        (home / name).mkdir()
    answer = client.post("/v1/saved-files/folder", json={"path": str(home / path)})
    assert answer.status_code == 400
    assert not list(home.rglob("*.pdf"))


def test_documents_itself_will_do_for_saving(client, home):
    path = {"path": str(home / "Documents")}
    assert client.post("/v1/saved-files/folder", json=path).status_code == 200
    with pytest.raises(study_folder.FolderError):
        study_folder.usable(path["path"])


def test_a_folder_that_went_away_is_said(client, home):
    folder = home / "Documents" / "JEE"
    folder.mkdir()
    client.post("/v1/saved-files/folder", json={"path": str(folder)})
    folder.rmdir()
    answer = save(client)
    assert answer.status_code == 409
    assert "Choose another folder" in answer.json()["detail"]


def test_only_a_pdf_can_be_saved(client, home, monkeypatch):
    assert save(client, data=b"#!/bin/sh").status_code == 415
    monkeypatch.setattr(saved_files, "MAX_BYTES", 10)
    assert save(client).status_code == 413
    assert not (home / "Documents" / "Jarvis").exists()


@pytest.mark.parametrize(
    ("title", "name"),
    [
        ("../../.zshrc", "zshrc"),
        ("/etc/passwd", "etc passwd"),
        ("What is F = ma?", "What is F = ma"),
        ("गति के नियम", "गति के नियम"),
        ("...", "Notes from Jarvis"),
        ("", "Notes from Jarvis"),
        ("word " * 40, ("word " * 14).strip()),
    ],
)
def test_file_names_are_harmless(title, name):
    assert saved_files.file_name(title) == name


def test_only_files_saved_here_are_shown_in_finder(client, home, monkeypatch):
    started: list[list[str]] = []
    monkeypatch.setattr(saved_files.sys, "platform", "darwin")
    monkeypatch.setattr(
        saved_files.subprocess, "Popen", lambda command, **_: started.append(command)
    )
    (home / "Documents" / "secret.pdf").write_bytes(PDF)
    show = "/v1/saved-files/show"
    secret = {"name": "secret.pdf", "folder": "Documents"}
    assert client.post(show, json=secret).status_code == 404
    save(client)
    laws = {"name": "Laws of motion.pdf", "folder": "Documents/Jarvis"}
    assert client.post(show, json={**laws, "folder": "Desktop"}).status_code == 404
    assert client.post(show, json=laws).status_code == 200
    path = home / "Documents" / "Jarvis" / "Laws of motion.pdf"
    assert started == [["/usr/bin/open", "-R", str(path)]]


def test_saved_answers_are_not_read_as_study_material(client, home, monkeypatch):
    folder = home / "Documents" / "JEE"
    folder.mkdir()
    client.post("/v1/saved-files/folder", json={"path": str(folder)})
    (folder / "book.pdf").write_bytes(PDF)
    save(client)
    assert Path(folder / "Laws of motion.pdf").exists()
    assert list(study_folder._look(folder).files) == ["book.pdf"]


def save_word(client, page="<h1>Laws</h1><p>F = ma</p>", folder=""):
    body = {"title": "Laws of motion", "page": page, "folder": str(folder)}
    return client.post("/v1/saved-files/word", json=body)


def test_a_word_file_goes_beside_the_pdf(client, home):
    save(client)
    answer = save_word(client).json()
    assert answer == {"name": "Laws of motion.docx", "folder": "Documents/Jarvis"}
    folder = home / "Documents" / "Jarvis"
    assert (folder / "Laws of motion.docx").read_bytes().startswith(b"PK")
    assert (folder / "Laws of motion.pdf").read_bytes() == PDF
    assert save_word(client).json()["name"] == "Laws of motion (2).docx"
    # It is Jarvis's own work, so it is not read as Study Material.
    assert str(folder / "Laws of motion.docx") in saved_files.saved_here()


def test_a_word_file_goes_to_the_folder_that_was_named(client, home):
    (home / "Downloads" / "JEE").mkdir(parents=True)
    answer = save_word(client, folder=home / "Downloads" / "JEE").json()
    assert answer["folder"] == "Downloads/JEE"
    assert (home / "Downloads" / "JEE" / answer["name"]).is_file()


def test_a_page_that_word_cannot_hold_says_what_to_do(client, home, monkeypatch):
    from openjarvis.server import word_file

    def broken(title, page):
        raise RecursionError

    monkeypatch.setattr(word_file, "make", broken)
    answer = save_word(client)
    assert answer.status_code == 422
    assert "Save it as a PDF instead" in answer.json()["detail"]
    assert not (home / "Documents" / "Jarvis").exists()
