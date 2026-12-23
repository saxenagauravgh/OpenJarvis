import plistlib

import pytest

from openjarvis.selfimprove import nightly as nt
from openjarvis.selfimprove.ledger import Ledger


@pytest.fixture(autouse=True)
def gate(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_GATE_DIR", str(tmp_path / "gate"))
    return tmp_path / "gate"


def ok_checks(**over):
    kw = dict(
        power=lambda: None, ram=lambda: 8.0, idle=lambda: 9999.0, disk=lambda p: 50.0
    )
    kw.update(over)
    return kw


def led(tmp_path, cap=5.0):
    return Ledger(tmp_path / "l.json", cap_usd=cap)


def test_preflight_ok(tmp_path):
    assert nt.preflight(tmp_path, ledger=led(tmp_path), **ok_checks()).ok


@pytest.mark.parametrize(
    "over,needle",
    [
        (dict(power=lambda: "the Mac is on battery"), "battery"),
        (dict(ram=lambda: 1.0), "memory"),
        (dict(disk=lambda p: 1.0), "disk"),
        (dict(idle=lambda: 5.0), "being used"),
    ],
)
def test_preflight_blocks(tmp_path, over, needle):
    pf = nt.preflight(tmp_path, ledger=led(tmp_path), **ok_checks(**over))
    assert not pf.ok and any(needle in r for r in pf.reasons)


def test_idle_check_optional(tmp_path):
    assert nt.preflight(
        tmp_path,
        require_idle=False,
        ledger=led(tmp_path),
        **ok_checks(idle=lambda: 0.0),
    ).ok


def test_budget_blocks(tmp_path):
    pf = nt.preflight(tmp_path, ledger=led(tmp_path, cap=0.0), **ok_checks())
    assert not pf.ok and any("budget" in r for r in pf.reasons)


def test_stop_and_resume(tmp_path):
    nt.stop()
    assert not nt.preflight(tmp_path, ledger=led(tmp_path), **ok_checks()).ok
    nt.resume()
    assert nt.preflight(tmp_path, ledger=led(tmp_path), **ok_checks()).ok


def test_breaker_trips_after_three_failures_and_resets(tmp_path):
    for _ in range(2):
        assert not nt.record_outcome(False, "bad").get("breaker_tripped")
    assert nt.record_outcome(False, "bad")["breaker_tripped"]
    assert not nt.preflight(tmp_path, ledger=led(tmp_path), **ok_checks()).ok
    nt.resume()
    assert nt.preflight(tmp_path, ledger=led(tmp_path), **ok_checks()).ok
    nt.record_outcome(False, "x")
    assert nt.record_outcome(True, "fine")["consecutive_failures"] == 0


def test_success_writes_latest_report(gate):
    nt.record_outcome(True, "all good")
    assert (gate / "reports" / "latest-self-improve.txt").read_text() == "all good\n"


def test_lock_is_exclusive():
    with nt.run_lock():
        with pytest.raises(nt.RunBlocked):
            with nt.run_lock():
                pass


def test_machine_parsers():
    assert nt.check_power("Now drawing from 'AC Power'\n") is None
    assert "battery" in nt.check_power("Now drawing from 'Battery Power'\n")
    vm = (
        "Mach Virtual Memory Statistics: (page size of 16384 bytes)\n"
        "Pages free: 100000.\nPages inactive: 100000.\n"
    )
    assert nt.free_ram_gb(vm) == pytest.approx(200000 * 16384 / 1e9)
    assert nt.idle_seconds('  "HIDIdleTime" = 700000000000\n') == pytest.approx(700.0)


def test_plist_runs_frozen_copy_without_keepalive(tmp_path):
    data = plistlib.loads(
        nt.build_plist(tmp_path / "repo", tmp_path / "frozen", hour=3)
    )
    assert data["Label"] == nt.LABEL
    assert data["KeepAlive"] is False and data["RunAtLoad"] is False
    assert data["StartCalendarInterval"] == {"Hour": 3, "Minute": 0}
    assert data["EnvironmentVariables"]["PYTHONPATH"].endswith("frozen/src")
    assert "nightly" in data["ProgramArguments"]


def test_frozen_dir_name_rules():
    with pytest.raises(ValueError):
        nt.frozen_dir("../evil")
    assert nt.frozen_dir("bootstrap-1").name == "gate-bootstrap-1"
