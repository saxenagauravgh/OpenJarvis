import sys
from dataclasses import dataclass

import pytest

from openjarvis.evals import report_card as rc
from openjarvis.evals.backends.tutor_http import TutorReply
from openjarvis.selfimprove import gate_dir as gd
from openjarvis.selfimprove.ledger import Ledger


@dataclass
class Item:
    item_id: str
    subject: str
    topic: str
    difficulty: int
    prompt: str
    answer: str


@dataclass
class Check:
    name: str
    passed: bool


@dataclass
class Case:
    case_id: str
    description: str
    prompt: str
    attachment_text: str | None
    manual: bool
    checker: object


def make_items(seed, n=6):
    out = []
    for i in range(n):
        subj, topic = [("maths", "algebra"), ("physics", "kinematics")][i % 2]
        out.append(Item(f"s{seed}-{i}", subj, topic, 1, f"Q{seed}:{i}", str(seed + i)))
    return out


def score(item, text):
    checks = [Check("final_answer", item.answer in text)]
    checks.append(Check("latex", "BROKEN$" not in text))
    return checks


class FakeBackend:
    model = "gem-x"

    def __init__(self, items, right=True, fail_on=None, attach_ok=True):
        self.items = {i.prompt: i for i in items}
        self.right = right
        self.fail_on = fail_on
        self.calls = 0
        self.attach_ok = attach_ok

    def ask(self, prompt, *, attachment_text=None, attachment_name="note.txt"):
        self.calls += 1
        if prompt == self.fail_on:
            return TutorReply(error="HTTP 500")
        if attachment_text is not None:
            text = "I read it: banana" if self.attach_ok else "I cannot read files"
        else:
            item = self.items.get(prompt)
            text = f"The answer is {item.answer}." if item and self.right else "dunno"
        return TutorReply(
            text=text,
            usage={"prompt_tokens": 1000, "completion_tokens": 1000},
            model_used="gem-x",
        )


def cases(backend_ok=True):
    def chk(text):
        return [Check("reads_upload", "banana" in text)]

    return [
        Case("upload", "reads", "what is in it", "banana", False, chk),
        Case("voice", "needs a person", "", None, True, None),
    ]


def run(backend, tmp_path, seed=7, n=6, cap=5.0, **kw):
    led = Ledger(tmp_path / "l.json", cap_usd=cap)
    items = make_items(seed, n)
    backend.items.update({i.prompt: i for i in items})
    return run_(backend, items, led, seed, **kw), led


def run_(backend, items, led, seed, **kw):
    return rc.run_report_card(
        backend,
        seed=seed,
        count=len(items),
        ledger=led,
        price_per_mtok=(1.0, 2.0),
        items=items,
        score=score,
        cases=cases(),
        **kw,
    )


def test_good_tutor(tmp_path):
    b = FakeBackend([])
    res, led = run(b, tmp_path)
    assert res["by_subject"] == {
        "maths": {"passed": 3, "total": 3},
        "physics": {"passed": 3, "total": 3},
    }
    assert res["format_pct"] == 100 and res["regressions_failed"] == 0
    assert res["manual"] == [{"case_id": "voice", "description": "needs a person"}]
    assert res["errors"] == 0 and res["model_measured"] == "gem-x"
    assert res["cost_usd"] == pytest.approx(7 * 3000 / 1e6)
    assert led.spent() == pytest.approx(res["cost_usd"])
    row = res["items"][0]
    assert set(row) >= {
        "item_id",
        "topic",
        "subject",
        "difficulty",
        "passed",
        "failed_checks",
        "answer_excerpt",
        "latency_s",
    }
    text = rc.render_report(res)
    assert "Measured model: gem-x (seed 7, 6 questions)" in text
    assert "Maths 3/3" in text and "Past bugs: 0 of 1 came back (1 need manual" in text
    assert "(estimate)" in text and "Verdict vs thresholds: PASS" in text


def test_broken_tutor_scores_low(tmp_path):
    b = FakeBackend([], right=False, attach_ok=False)
    res, _ = run(b, tmp_path)
    assert sum(r["passed"] for r in res["items"]) == 0
    assert res["regressions_failed"] == 1
    text = rc.render_report(res)
    assert "FAIL" in text and "came back" in text and "Weakest topics" in text


def test_transport_error_counts_as_failed(tmp_path):
    items = make_items(7)
    b = FakeBackend(items, fail_on=items[0].prompt)
    res, _ = run(b, tmp_path)
    assert res["errors"] == 1
    assert res["items"][0]["passed"] is False
    assert res["by_subject"]["maths"]["passed"] == 2


def test_same_seed_deterministic():
    assert [i.prompt for i in make_items(3)] == [i.prompt for i in make_items(3)]
    assert [i.prompt for i in make_items(3)] != [i.prompt for i in make_items(4)]


def test_budget_refusal_stops_cleanly(tmp_path):
    b = FakeBackend([])
    res, led = run(b, tmp_path, cap=0.0001)
    assert b.calls == 0 and res["stopped_early"] and res["items"] == []
    assert "Stopped early" in rc.render_report(res)
    b2 = FakeBackend([])
    res2, _ = run(b2, tmp_path / "x", cap=0.01)  # ~0.006 per call estimate
    assert 0 < b2.calls < 7 and res2["stopped_early"]


def test_concurrency_two(tmp_path):
    res, _ = run(FakeBackend([]), tmp_path, concurrency=5)
    assert res["errors"] == 0 and len(res["items"]) == 6


def _res(topics, **kw):
    items = []
    for t, (p, n) in topics.items():
        items += [{"passed": i < p, "topic": t} for i in range(n)]
    base = {
        "items": items,
        "by_topic": {t: {"passed": p, "total": n} for t, (p, n) in topics.items()},
        "format_pct": 100,
        "regressions_failed": 0,
    }
    base.update(kw)
    return base


def test_compare_thresholds():
    base = _res({"a": (10, 10), "b": (10, 10)})
    assert rc.compare(base, _res({"a": (10, 10), "b": (10, 10)}))["verdict"] == "PASS"
    r = rc.compare(base, _res({"a": (10, 10), "b": (10, 10)}, format_pct=99))
    assert r["verdict"] == "FAIL" and "formats" in r["reasons"][0]
    r = rc.compare(base, _res({"a": (10, 10), "b": (10, 10)}, regressions_failed=1))
    assert r["verdict"] == "FAIL"
    r = rc.compare(base, _res({"a": (7, 10), "b": (10, 10)}))
    assert r["verdict"] == "FAIL" and any("a dropped" in x for x in r["reasons"])
    # one item lost: inconclusive, not a hard fail
    r = rc.compare(base, _res({"a": (9, 10), "b": (10, 10)}))
    assert r["verdict"] == "INCONCLUSIVE" and r["inconclusive"]
    # same results but looser threshold passes
    r = rc.compare(
        base,
        _res({"a": (8, 10), "b": (10, 10)}),
        {"correctness_drop_max_items": 5, "topic_drop_max_pct": 50},
    )
    assert r["verdict"] == "PASS"
    assert rc.compare(None, _res({"a": (1, 1)}))["verdict"] == "PASS"


def test_save_result(tmp_path):
    p = rc.save_result({"a": 1}, tmp_path / "r" / "x.json")
    assert p.read_text().strip().startswith("{")
    assert (p.stat().st_mode & 0o077) == 0


# ---- managed server --------------------------------------------------------
def test_child_env_has_no_inherited_secrets(tmp_path):
    parent = {
        "PATH": "/bin",
        "LANG": "C",
        "FOO_API_KEY": "leak1",
        "GEMINI_API_KEY": "leak2",
        "HOME": "/home/x",
        "AWS_SECRET": "leak3",
    }
    env = rc.build_child_env(
        port=8100, api_key="tok", home=tmp_path, gemini_key="evalkey", parent_env=parent
    )
    assert env["GEMINI_API_KEY"] == "evalkey"
    assert "leak1" not in env.values() and "leak2" not in env.values()
    assert "leak3" not in env.values() and "FOO_API_KEY" not in env
    assert env["HOME"] == str(tmp_path) and env["OPENJARVIS_HOME"] == str(tmp_path)
    assert env["OPENJARVIS_API_KEY"] == "tok" and env["PATH"] == "/bin"


def test_managed_server_refuses_live_port(tmp_path):
    with pytest.raises(gd.GateConfigError):
        with rc.managed_server(port=8000, gemini_key="k"):
            pass


def test_managed_server_needs_eval_env(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_GATE_DIR", str(tmp_path))
    with pytest.raises(gd.GateConfigError):
        with rc.managed_server(port=8101):
            pass
    f = tmp_path / "eval.env"
    f.write_text("OTHER=1\n")
    f.chmod(0o600)
    with pytest.raises(gd.GateConfigError) as exc:
        with rc.managed_server(port=8101):
            pass
    assert "GEMINI_API_KEY" in str(exc.value)


def test_managed_server_runs_fake_command_and_cleans_up(tmp_path, monkeypatch):
    monkeypatch.setenv("FOO_API_KEY", "leak")
    out = tmp_path / "env.txt"
    script = (
        "import os,time,sys;"
        f"open({str(out)!r},'w').write("
        "repr(sorted(os.environ)) + os.environ['OPENJARVIS_HOME']);"
        "time.sleep(30)"
    )
    with rc.managed_server(
        port=8102, gemini_key="k", wait=False, command=[sys.executable, "-c", script]
    ) as info:
        import time

        for _ in range(50):
            if out.exists() and out.read_text():
                break
            time.sleep(0.1)
        text = out.read_text()
        assert "FOO_API_KEY" not in text and "GEMINI_API_KEY" in text
        assert info.base_url == "http://127.0.0.1:8102"
        home = info.home
        proc = info.process
        assert home.exists()
    assert proc.poll() is not None
    assert not home.exists()


def test_cli_config_problem_exits_3(tmp_path, monkeypatch):
    from click.testing import CliRunner

    from openjarvis.cli import cli

    monkeypatch.setenv("JARVIS_GATE_DIR", str(tmp_path))
    res = CliRunner().invoke(cli, ["report-card", "--count", "3", "--seed", "1"])
    assert res.exit_code == 3
    assert "eval.env" in res.output and "chmod 600" in res.output
