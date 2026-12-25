"""Study Material that follows a folder: what is read, updated and taken out."""

from __future__ import annotations

import asyncio
import hashlib
import os
import time
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from openjarvis.connectors.store import KnowledgeStore  # noqa: E402
from openjarvis.server import (  # noqa: E402
    ocr,
    study_folder,
    study_routes,
    upload_router,
)

SHELF = "upload"


@pytest.fixture
def home(tmp_path, monkeypatch):
    place = (tmp_path / "home").resolve()
    (place / "Documents" / "JEE").mkdir(parents=True)
    monkeypatch.setattr(study_folder, "_home", lambda: place)
    monkeypatch.setattr(study_folder, "DEFAULT_CONFIG_DIR", tmp_path / "config")
    monkeypatch.setattr(study_folder, "SETTLE_SECONDS", -5.0)
    monkeypatch.setattr(study_folder, "_LOCK", asyncio.Lock())
    db = tmp_path / "knowledge.db"
    monkeypatch.setattr(upload_router, "open_store", lambda: KnowledgeStore(db))
    return place


@pytest.fixture
def jee(home):
    folder = home / "Documents" / "JEE"
    (folder / "torque.txt").write_text("Torque is the turning effect of a force.")
    (folder / "Chemistry").mkdir()
    (folder / "Chemistry" / "redox.md").write_text("Oxidation is loss of electrons.")
    return folder


def follow(folder: Path, shelf: str = SHELF) -> dict:
    async def run():
        await study_folder.choose(shelf, str(folder))
        await study_folder.check(shelf)

    asyncio.run(run())
    return study_folder.status(shelf)


def check(shelf: str = SHELF) -> dict:
    asyncio.run(study_folder.check(shelf))
    return study_folder.status(shelf)


def documents(shelf: str = SHELF) -> dict[str, str]:
    """The text of each document, by its name."""
    with upload_router.open_store() as store:
        rows = store._conn.execute(
            "SELECT title, content FROM knowledge_chunks WHERE source = ?", (shelf,)
        ).fetchall()
    return {row["title"]: row["content"] for row in rows}


def ids() -> dict[str, str]:
    with upload_router.open_store() as store:
        rows = store._conn.execute("SELECT title, doc_id FROM knowledge_chunks")
        return {row["title"]: row["doc_id"] for row in rows}


def test_new_changed_and_deleted_files_are_picked_up(jee):
    state = follow(jee)
    assert state["files"] == 2 and state["checked"] and not state["problem"]
    assert set(documents()) == {"torque.txt", "redox.md"}

    before = ids()
    (jee / "torque.txt").write_text("Torque equals r cross F.")
    (jee / "optics.txt").write_text("Light bends towards the normal.")
    (jee / "Chemistry" / "redox.md").unlink()
    assert check()["files"] == 2
    assert documents() == {
        "torque.txt": "Torque equals r cross F.",
        "optics.txt": "Light bends towards the normal.",
    }
    # Nothing is read again while it has not changed.
    after = ids()
    assert after["torque.txt"] != before["torque.txt"]
    check()
    assert ids() == after


def test_a_renamed_file_is_not_read_again(jee, monkeypatch):
    follow(jee)
    before = ids()["torque.txt"]
    (jee / "torque.txt").rename(jee / "Chemistry" / "rotation.txt")

    async def boom(*args, **kwargs):  # pragma: no cover - must not run
        raise AssertionError("read again")

    monkeypatch.setattr(upload_router, "read_document", boom)
    check()
    assert ids()["rotation.txt"] == before and "torque.txt" not in ids()


def test_a_missing_folder_does_not_empty_the_study_material(jee):
    follow(jee)
    jee.rename(jee.parent / "elsewhere")
    state = check()
    assert "not there now" in state["problem"] and state["files"] == 2
    (jee.parent / "elsewhere").rename(jee)
    assert not check()["problem"]


@pytest.mark.skipif(
    os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs folder permissions",
)
def test_a_closed_folder_inside_keeps_what_was_read(jee):
    follow(jee)
    (jee / "Chemistry").chmod(0)
    try:
        assert check()["files"] == 2
    finally:
        (jee / "Chemistry").chmod(0o700)


def test_the_same_content_is_kept_once_until_the_last_copy_goes(jee):
    (jee / "copy.txt").write_text((jee / "torque.txt").read_text())
    follow(jee)
    assert len(documents()) == 2
    (jee / "copy.txt").unlink()
    check()
    assert "Torque is the turning effect of a force." in documents().values()
    (jee / "torque.txt").unlink()
    check()
    assert set(documents()) == {"redox.md"}


def test_an_upload_is_never_deleted_because_of_the_folder(jee):
    text = (jee / "torque.txt").read_text()
    with upload_router.open_store() as store:
        upload_router.save_document(
            store,
            [upload_router.Part(text)],
            title="mine.txt",
            doc_type="txt",
            digest=hashlib.sha256(text.encode()).hexdigest(),
        )
    follow(jee)
    assert set(documents()) == {"mine.txt", "redox.md"}
    (jee / "torque.txt").unlink()
    check()
    asyncio.run(study_folder.stop(SHELF))
    assert set(documents()) == {"mine.txt"}
    assert study_folder.status(SHELF) == {"path": ""}
    assert (jee / "Chemistry" / "redox.md").exists()


def test_a_document_deleted_in_the_app_stays_deleted(jee):
    follow(jee)
    with upload_router.open_store() as store:
        store.delete(ids()["torque.txt"])
    assert check()["files"] == 1
    assert set(documents()) == {"redox.md"}


def test_private_hidden_and_linked_files_are_left_alone(jee, home):
    secret = home / "secret.txt"
    secret.write_text("private")
    for name in ("passwords.txt", "credentials.txt", ".hidden.txt", "~$open.docx"):
        (jee / name).write_text("private")
    (jee / "movie.mp4").write_bytes(b"x")
    try:
        (jee / "link.txt").symlink_to(secret)
        (jee / "linked").symlink_to(home)
    except OSError:
        pass  # Windows needs a special right for links
    follow(jee)
    assert set(documents()) == {"torque.txt", "redox.md"}


def test_scans_never_leave_this_computer(jee, monkeypatch):
    asked = []

    async def read_pages(data, mime, pages=None, *, allow_cloud, allow_local=True):
        asked.append(allow_cloud)
        return ocr.Reading([], "", False)

    monkeypatch.setattr(ocr, "read_pages", read_pages)
    (jee / "photo.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 50)
    state = follow(jee)
    assert asked == [False]
    (unread,) = state["unread"]
    assert unread["name"] == "photo.png" and "Upload Files" in unread["why"]
    check()
    assert asked == [False]  # not tried again until it changes


def test_a_file_that_cannot_be_opened_is_tried_again(jee, monkeypatch):
    real = Path.read_bytes
    offline = [True]

    def read_bytes(self):
        if offline[0] and self.name == "torque.txt":
            raise OSError("offline")
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    state = follow(jee)
    assert state["files"] == 1 and "try again" in state["unread"][0]["why"]
    offline[0] = False
    state = check()
    assert state["files"] == 2 and not state["unread"]


def test_a_damaged_file_does_not_stop_the_others(jee):
    (jee / "bad.pdf").write_bytes(b"%PDF-1.4 broken")
    state = follow(jee)
    assert state["files"] == 2
    assert [item["name"] for item in state["unread"]] == ["bad.pdf"]


def test_there_is_a_limit_and_files_already_read_stay(jee, monkeypatch):
    monkeypatch.setattr(study_folder, "MAX_FILES", 2)
    follow(jee)
    (jee / "aaa.txt").write_text("A new file that sorts first.")
    state = check()
    assert state["leftOut"] == 1 and set(documents()) == {"torque.txt", "redox.md"}
    monkeypatch.setattr(study_folder, "MAX_SEEN", 2)
    assert "Choose a smaller one" in check()["problem"]
    assert len(documents()) == 2


def test_a_file_still_being_copied_waits(jee, monkeypatch):
    monkeypatch.setattr(study_folder, "SETTLE_SECONDS", 60.0)
    assert follow(jee)["files"] == 0
    monkeypatch.setattr(study_folder, "SETTLE_SECONDS", -5.0)
    assert check()["files"] == 2


def test_choosing_another_folder_takes_the_first_one_out(jee, home):
    follow(jee)
    other = home / "Physics"
    other.mkdir()
    (other / "waves.txt").write_text("Waves carry energy.")
    follow(other)
    assert set(documents()) == {"waves.txt"}


def test_each_assistant_has_its_own_folder(jee, home):
    other = home / "Cooking"
    other.mkdir()
    (other / "dal.txt").write_text("Soak the dal.")
    follow(jee)
    follow(other, "upload:cook")
    assert set(documents("upload:cook")) == {"dal.txt"}
    asyncio.run(study_folder.stop("upload:cook"))
    assert not documents("upload:cook") and len(documents()) == 2


def test_stopping_does_not_wait_for_a_long_check(jee, monkeypatch):
    for number in range(5):
        (jee / f"book{number}.txt").write_text(f"Book number {number}.")
    read = []

    async def run():
        started = asyncio.Event()

        async def slow(data, ext, allow_cloud):
            read.append(ext)
            started.set()
            await asyncio.sleep(0.05)
            return upload_router.FileText([upload_router.Part(data.decode())])

        monkeypatch.setattr(upload_router, "read_document", slow)
        await study_folder.choose(SHELF, str(jee))
        checking = asyncio.create_task(study_folder.check(SHELF))
        await started.wait()
        await study_folder.stop(SHELF)
        await checking

    asyncio.run(run())
    assert len(read) == 1 and not documents()
    assert study_folder.status(SHELF) == {"path": ""}


def test_whole_accounts_and_system_folders_are_refused(home, tmp_path):
    for name in ("Desktop", "Downloads", ".ssh", "Library/Mail", "Books"):
        (home / name).mkdir(parents=True)
    cloud = home / "Library" / "CloudStorage" / "GoogleDrive-me" / "My Drive"
    (cloud / "JEE").mkdir(parents=True)
    (home / "file.txt").write_text("x")
    refused = [
        home,
        home.parent,
        Path(home.anchor),
        home / "Documents",
        home / "Downloads",
        home / ".ssh",
        home / "Library" / "Mail",
        home / "Library" / "CloudStorage" / "GoogleDrive-me",
        home / "file.txt",
        home / "nowhere",
        tmp_path,
    ]
    for folder in refused:
        with pytest.raises(study_folder.FolderError):
            study_folder.usable(str(folder))
    for folder in (home / "Books", home / "Documents" / "JEE", cloud / "JEE"):
        assert study_folder.usable(str(folder)) == folder


def test_a_damaged_list_starts_again(jee, tmp_path):
    follow(jee)
    (tmp_path / "config" / "study-folders.json").write_text("{broken")
    assert study_folder.status(SHELF) == {"path": ""}


def test_the_app_can_choose_check_and_stop(jee, home):
    app = FastAPI()
    app.include_router(study_routes.router)
    url = "/v1/study/folder"

    def finished(client) -> dict:
        for _ in range(200):
            state = client.get(url).json()
            if not state["checking"]:
                return state
            time.sleep(0.02)
        raise AssertionError("still checking")

    with TestClient(app) as client:
        assert client.get(url).json() == {"path": ""}
        refused = client.post(url, json={"path": str(home / "Documents")})
        assert refused.status_code == 400 and "private" in refused.json()["detail"]
        unknown = client.post(url, json={"path": str(jee), "assistant": "nobody"})
        assert unknown.status_code == 404

        chosen = client.post(url, json={"path": str(jee)}).json()
        assert chosen["path"] == str(jee)
        assert finished(client)["files"] == 2
        (jee / "optics.txt").write_text("Light bends.")
        client.post(f"{url}/check", json={})
        assert finished(client)["files"] == 3
        assert client.delete(url).json() == {"path": ""}
        assert not documents() and (jee / "optics.txt").exists()
