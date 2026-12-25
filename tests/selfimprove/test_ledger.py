import json
import subprocess
import sys
import threading
from datetime import datetime, timezone

import pytest

from openjarvis.selfimprove import gate_dir as gd
from openjarvis.selfimprove.ledger import BudgetExceeded, Ledger


class Clock:
    def __init__(self, dt):
        self.dt = dt

    def __call__(self):
        return self.dt


def _ledger(tmp_path, **kw):
    return Ledger(tmp_path / "sub" / "ledger.json", **kw)


def test_record_check_remaining(tmp_path, monkeypatch):
    monkeypatch.delenv("JARVIS_MONTHLY_CAP_USD", raising=False)
    led = _ledger(tmp_path)
    assert led.cap == 5.0 and led.spent() == 0
    led.record(1.25, "a", tokens=10)
    assert led.spent() == pytest.approx(1.25)
    assert led.remaining() == pytest.approx(3.75)
    led.check(3.75)
    with pytest.raises(BudgetExceeded) as exc:
        led.check(3.76)
    assert "monthly" in str(exc.value)


def test_cap_from_env_and_param(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_MONTHLY_CAP_USD", "2")
    assert _ledger(tmp_path).cap == 2.0
    assert _ledger(tmp_path, cap_usd=9).cap == 9.0


def test_cap_from_file(tmp_path, monkeypatch):
    monkeypatch.delenv("JARVIS_MONTHLY_CAP_USD", raising=False)
    p = tmp_path / "ledger.json"
    p.write_text(json.dumps({"cap_usd": 7.5}))
    assert Ledger(p).cap == 7.5


def test_month_rollover(tmp_path, monkeypatch):
    monkeypatch.delenv("JARVIS_MONTHLY_CAP_USD", raising=False)
    clock = Clock(datetime(2026, 1, 31, 23, 59, tzinfo=timezone.utc))
    led = _ledger(tmp_path, clock=clock)
    led.record(4.0, "x")
    assert led.spent() == 4.0
    clock.dt = datetime(2026, 2, 1, 0, 1, tzinfo=timezone.utc)
    assert led.spent() == 0.0
    led.record(1.0, "y")
    clock.dt = datetime(2026, 1, 31, 23, 59, tzinfo=timezone.utc)
    assert led.spent() == 4.0


def test_corrupt_file_is_set_aside(tmp_path, caplog):
    p = tmp_path / "ledger.json"
    p.write_text("{not json")
    led = Ledger(p, cap_usd=5)
    assert led.spent() == 0.0
    assert (tmp_path / "ledger.json.bad").exists()
    led.record(1, "z")
    assert led.spent() == 1.0


def test_concurrent_records(tmp_path):
    led = _ledger(tmp_path, cap_usd=100)
    other = Ledger(led.path, cap_usd=100)

    def work(L):
        for _ in range(20):
            L.record(0.01, "t", tokens=1)

    threads = [
        threading.Thread(target=work, args=(led if i % 2 else other,)) for i in range(6)
    ]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert led.spent() == pytest.approx(1.2)


def test_gate_dir_env_and_ensure(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_GATE_DIR", str(tmp_path / "g"))
    path = gd.ensure_gate_dir()
    assert path == tmp_path / "g"
    assert (path.stat().st_mode & 0o777) == 0o700
    readme = path / "README.txt"
    readme.write_text("mine")
    gd.ensure_gate_dir()
    assert readme.read_text() == "mine"


def test_read_env_file_permissions(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_GATE_DIR", str(tmp_path))
    f = tmp_path / "eval.env"
    f.write_text("# c\nGEMINI_API_KEY='abc'\nexport X=1\n")
    f.chmod(0o644)
    with pytest.raises(gd.GateConfigError) as exc:
        gd.read_env_file("eval.env")
    assert "chmod 600" in str(exc.value) and "abc" not in str(exc.value)
    f.chmod(0o600)
    assert gd.read_env_file("eval.env") == {"GEMINI_API_KEY": "abc", "X": "1"}
    with pytest.raises(gd.GateConfigError):
        gd.read_env_file("missing.env")


def test_thresholds_defaults_and_override(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_GATE_DIR", str(tmp_path))
    assert gd.thresholds()["topic_drop_max_pct"] == 10
    (tmp_path / "thresholds.json").write_text('{"topic_drop_max_pct": 20, "bad": 1}')
    t = gd.thresholds()
    assert t["topic_drop_max_pct"] == 20 and "bad" not in t
    (tmp_path / "thresholds.json").write_text("nope")
    assert gd.thresholds()["format_pct_min"] == 100


def test_ledger_loads_without_fcntl():
    """Every command imports the ledger, and Windows has no ``fcntl``."""
    code = (
        "import sys; sys.modules['fcntl'] = None\nimport openjarvis.selfimprove.ledger"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-800:]
