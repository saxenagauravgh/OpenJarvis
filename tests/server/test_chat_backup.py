"""Daily chat copies: saved, listed, read back, pruned and private."""

from __future__ import annotations

import stat

import pytest

pytest.importorskip("fastapi")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from openjarvis.server import chat_backup  # noqa: E402

URL = "/v1/chat-backups"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_backup, "get_config_dir", lambda: tmp_path)
    app = FastAPI()
    app.include_router(chat_backup.router)
    return TestClient(app)


def test_a_backup_can_be_listed_and_read_back(client, tmp_path):
    chats = [{"id": "a", "title": "\u092c\u0932", "messages": []}]
    assert client.get(URL).json() == {"backups": []}
    assert client.post(URL, json={"chats": chats}).json() == {"saved": 1}
    (listed,) = client.get(URL).json()["backups"]
    assert listed["chats"] == 1
    assert client.get(f"{URL}/{listed['date']}").json() == {"chats": chats}
    (stored,) = (tmp_path / "chat-backups").iterdir()
    assert stat.S_IMODE(stored.stat().st_mode) == 0o600


def test_a_later_copy_of_the_day_keeps_what_is_gone(client):
    first = [{"id": "a", "title": "old"}, {"id": "b"}]
    client.post(URL, json={"chats": first})
    client.post(URL, json={"chats": [{"id": "a", "title": "new"}]})
    (listed,) = client.get(URL).json()["backups"]
    kept = client.get(f"{URL}/{listed['date']}").json()["chats"]
    assert kept == [{"id": "a", "title": "new"}, {"id": "b"}]


def test_only_the_newest_days_are_kept(client, tmp_path):
    for day in range(1, 20):
        chat_backup.save([{"id": "x"}], f"2026-01-{day:02d}")
    days = [backup["date"] for backup in client.get(URL).json()["backups"]]
    assert len(days) == chat_backup.KEEP_DAYS
    assert (days[0], days[-1]) == ("2026-01-19", "2026-01-06")


@pytest.mark.parametrize("body", [b"", b"[]", b'{"chats": []}', b'{"chats": 3}'])
def test_nothing_never_replaces_a_copy(client, body):
    assert client.post(URL, content=body).status_code == 400
    assert client.get(URL).json() == {"backups": []}


def test_a_damaged_copy_does_not_hide_the_others(client, tmp_path):
    chat_backup.save([{"id": "x"}], "2026-01-01")
    (tmp_path / "chat-backups" / "chats-2026-01-02.json").write_text("{")
    days = [backup["date"] for backup in client.get(URL).json()["backups"]]
    assert days == ["2026-01-01"]
    assert client.get(f"{URL}/2026-01-02").status_code == 422


@pytest.mark.parametrize("day", ["2026-01-01", "..%2f..%2fconfig", "x"])
def test_only_backup_files_can_be_read(client, day):
    assert client.get(f"{URL}/{day}").status_code == 404


def test_too_large_and_other_websites_are_refused(client, monkeypatch):
    evil = {"Origin": "https://evil.example"}
    assert client.get(URL, headers=evil).status_code == 403
    assert client.post(URL, json={"chats": [1]}, headers=evil).status_code == 403
    monkeypatch.setattr(chat_backup, "MAX_BYTES", 10)
    assert client.post(URL, json={"chats": ["long enough"]}).status_code == 413
