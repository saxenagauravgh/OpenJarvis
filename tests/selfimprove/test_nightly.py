import plistlib
from datetime import datetime, timedelta, timezone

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
    data = plistlib.loads(nt.build_plist(tmp_path / "repo", tmp_path / "frozen"))
    assert data["Label"] == nt.LABEL
    assert data["KeepAlive"] is False and data["RunAtLoad"] is False
    # Every hour: at one fixed time the Mac would be asleep or in use.
    assert data["StartCalendarInterval"] == {"Minute": 0}
    assert data["ProgramArguments"][0] == "/usr/bin/caffeinate"
    assert data["EnvironmentVariables"]["PYTHONPATH"].endswith("frozen/src")
    assert "nightly" in data["ProgramArguments"]


def test_frozen_dir_name_rules():
    with pytest.raises(ValueError):
        nt.frozen_dir("../evil")
    assert nt.frozen_dir("bootstrap-1").name == "gate-bootstrap-1"


def test_one_run_a_day():
    assert not nt.ran_today()
    nt.record_outcome(True, "fine")
    now = datetime.now(timezone.utc)
    assert nt.ran_today() and nt.ran_today(now + timedelta(hours=19))
    assert not nt.ran_today(now + timedelta(hours=21))
    assert not nt.ran_today(now - timedelta(days=3))  # the clock was set back


def test_skipped_nights_are_remembered_until_a_run():
    nt.record_skip(["the Mac is on battery"])
    st = nt.record_skip(["the Mac is being used"])
    assert st["skips_since_run"] == 2
    assert st["last_skip_reasons"] == ["the Mac is being used"]
    assert "consecutive_failures" not in st and not nt.ran_today()
    assert nt.record_outcome(True, "fine")["skips_since_run"] == 0


def test_nights_that_bring_nothing_pause_the_runs(tmp_path):
    for _ in range(nt.EMPTY_LIMIT - 1):
        assert not nt.record_outcome(True, "none", empty=True).get("breaker_tripped")
    assert "last_success" not in nt.load_state()
    st = nt.record_outcome(True, "none", empty=True)
    assert st["breaker_tripped"] and "brought nothing" in st["paused_because"]
    pf = nt.preflight(tmp_path, ledger=led(tmp_path), **ok_checks())
    assert any("brought nothing" in reason for reason in pf.reasons)
    nt.resume()
    assert not nt.record_outcome(True, "none", empty=True)["breaker_tripped"]


def test_a_night_with_something_new_starts_the_count_again():
    nt.record_outcome(True, "none", empty=True)
    assert nt.record_outcome(True, "one")["empty_in_a_row"] == 0


def test_the_schedule_skips_quietly_and_status_says_why(tmp_path, monkeypatch):
    from click.testing import CliRunner

    from openjarvis.cli.self_improve_cmd import self_improve

    monkeypatch.setattr(
        nt, "preflight", lambda *a, **k: nt.Preflight(False, ["the Mac is on battery"])
    )
    run = CliRunner().invoke
    assert "on battery" in run(self_improve, ["nightly", "--repo", "."]).output
    assert "Tried 1 time(s)" in run(self_improve, ["status"]).output
    nt.record_outcome(True, "fine")
    assert run(self_improve, ["nightly", "--repo", "."]).output == ""


def test_status_tells_when_the_schedule_was_switched_off(tmp_path, monkeypatch):
    import subprocess

    plist, codes = tmp_path / "job.plist", [113, 0]
    monkeypatch.setattr(nt, "plist_path", lambda: plist)
    monkeypatch.setattr(
        nt.subprocess,
        "run",
        lambda args, **kw: subprocess.CompletedProcess(args, codes.pop(0)),
    )
    assert nt.schedule_state() == "not installed"
    plist.write_text("x")
    assert nt.schedule_state().startswith("switched off")
    assert nt.schedule_state() == "on"
