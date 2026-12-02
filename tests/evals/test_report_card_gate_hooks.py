import sys
import time

import pytest

from openjarvis.evals import report_card as rc
from openjarvis.selfimprove import gate_dir as gd
from openjarvis.selfimprove.ledger import Ledger
from tests.evals.test_report_card import FakeBackend, cases, make_items, score


def test_keep_answers_default_off_and_on(tmp_path):
    items = make_items(1)
    led = Ledger(path=tmp_path / "l.json", cap_usd=50)
    off = rc.run_report_card(
        FakeBackend(items),
        seed=1,
        items=items,
        score=score,
        regression=False,
        ledger=led,
    )
    assert "answers" not in off
    on = rc.run_report_card(
        FakeBackend(items),
        seed=1,
        items=items,
        score=score,
        cases=cases(),
        ledger=led,
        keep_answers=True,
    )
    assert on["answers"][items[0].item_id] == f"The answer is {items[0].answer}."
    assert any(k not in {i.item_id for i in items} for k in on["answers"])


def test_build_child_env_pythonpath_and_extra():
    env = rc.build_child_env(
        port=8100, api_key="t", home=rc.Path("/h"), gemini_key="g",
        parent_env={"PATH": "/bin", "PYTHONPATH": "/leak"},
        pythonpath="/snap/src", extra_env={"FOO_MODE": "1"},
    )  # fmt: skip
    assert env["PYTHONPATH"] == "/snap/src" and env["FOO_MODE"] == "1"
    env = rc.build_child_env(
        port=8100, api_key="t", home=rc.Path("/h"), gemini_key="g",
        parent_env={"PATH": "/bin", "PYTHONPATH": "/leak"},
    )  # fmt: skip
    assert "PYTHONPATH" not in env


@pytest.mark.parametrize(
    "name",
    [
        "MY_API_KEY",
        "tokenX",
        "A_SECRET",
        "PASSWORD",
        "credential1",
        "OAUTH_X",
        "OPENJARVIS_HOME",
    ],
)
def test_extra_env_rejects_secret_like_and_reserved(name):
    with pytest.raises(gd.GateConfigError):
        rc.build_child_env(
            port=8100, api_key="t", home=rc.Path("/h"), gemini_key="g",
            parent_env={}, extra_env={name: "v"},
        )  # fmt: skip


def test_managed_server_passes_only_pythonpath(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", "/leak")
    out = tmp_path / "env.txt"
    script = (
        "import os,time;"
        f"open({str(out)!r},'w').write(os.environ.get('PYTHONPATH','')"
        "+'|'+os.environ.get('FOO_MODE',''));time.sleep(30)"
    )
    with rc.managed_server(
        port=8103, gemini_key="k", wait=False, pythonpath=tmp_path / "snap" / "src",
        extra_env={"FOO_MODE": "x"}, command=[sys.executable, "-c", script],
    ):  # fmt: skip
        for _ in range(50):
            if out.exists() and out.read_text():
                break
            time.sleep(0.1)
        assert out.read_text() == f"{tmp_path / 'snap' / 'src'}|x"


def test_managed_server_still_refuses_live_port_with_pythonpath(tmp_path):
    with pytest.raises(gd.GateConfigError):
        with rc.managed_server(port=8000, gemini_key="k", pythonpath=tmp_path):
            pass


def test_managed_server_bad_extra_env_leaves_no_home(tmp_path):
    import glob
    import tempfile

    before = set(glob.glob(f"{tempfile.gettempdir()}/jarvis-reportcard-*"))
    with pytest.raises(gd.GateConfigError):
        with rc.managed_server(port=8104, gemini_key="k", extra_env={"X_TOKEN": "1"}):
            pass
    assert set(glob.glob(f"{tempfile.gettempdir()}/jarvis-reportcard-*")) == before
