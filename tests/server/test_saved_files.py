"""PDFs that are saved in the user's folder: new files only, and only PDFs."""

from __future__ import annotations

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


def save(client, title="Laws of motion", data=PDF):
    files = {"file": ("page.pdf", data, "application/pdf")}
    return client.post("/v1/saved-files", data={"title": title}, files=files)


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
    assert client.post(show, json={"name": "secret.pdf"}).status_code == 404
    save(client)
    assert client.post(show, json={"name": "Laws of motion.pdf"}).status_code == 200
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
