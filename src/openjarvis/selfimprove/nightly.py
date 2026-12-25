"""Unattended nightly runs: safety checks, stop switch, circuit breaker, schedule.

The nightly job refuses to start unless every check holds:

* no ``STOP`` file in the gate folder (``jarvis self-improve stop``);
* the circuit breaker is not tripped (3 failed nights in a row trip it;
  ``jarvis self-improve resume`` clears it);
* no other run holds the lock;
* the Mac is on mains power, has enough free memory and disk, and (when
  required) has been idle for a while;
* the monthly budget has room.
"""

from __future__ import annotations

import fcntl
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterator, Optional

from openjarvis.selfimprove.gate_dir import ensure_gate_dir, gate_dir
from openjarvis.selfimprove.ledger import Ledger

LABEL = "com.openjarvis.selfimprove"
BREAKER_LIMIT = 3
#: Nights that cost something and brought nothing, before runs are paused.
EMPTY_LIMIT = 5
#: An 8 GB Mac that is doing nothing has about 2 GB to spare.
MIN_FREE_RAM_GB = 1.5
MIN_FREE_DISK_GB = 3.0
MIN_IDLE_S = 600
MIN_BUDGET_USD = 0.05
#: One run a day. The schedule tries every hour, as the Mac may be asleep.
MIN_HOURS_BETWEEN = 20


class RunBlocked(RuntimeError):
    pass


def stop_file() -> Path:
    return gate_dir() / "STOP"


def state_file() -> Path:
    return gate_dir() / "nightly-state.json"


def load_state() -> dict:
    try:
        data = json.loads(state_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(data: dict) -> None:
    path = state_file()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def stop(reason: str = "stopped by owner") -> Path:
    ensure_gate_dir()
    p = stop_file()
    p.write_text(reason + "\n", encoding="utf-8")
    return p


def resume() -> None:
    try:
        stop_file().unlink()
    except FileNotFoundError:
        pass
    st = load_state()
    st["consecutive_failures"] = 0
    st["empty_in_a_row"] = 0
    st["breaker_tripped"] = False
    save_state(st)


# -- machine checks (each returns None when fine, else a reason) -------------
def _run(cmd: list[str]) -> str:
    try:
        return subprocess.run(
            cmd, capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def check_power(out: Optional[str] = None) -> Optional[str]:
    text = out if out is not None else _run(["/usr/bin/pmset", "-g", "batt"])
    if "AC Power" in text:
        return None
    if not text.strip():
        return "could not read the power state"
    return "the Mac is on battery"


def free_ram_gb(out: Optional[str] = None) -> float:
    text = out if out is not None else _run(["/usr/bin/vm_stat"])
    m = re.search(r"page size of (\d+) bytes", text)
    page = int(m.group(1)) if m else 16384
    total = 0
    for key in ("Pages free", "Pages inactive", "Pages speculative", "Pages purgeable"):
        mm = re.search(rf"{key}:\s+(\d+)", text)
        if mm:
            total += int(mm.group(1))
    return total * page / 1e9


def idle_seconds(out: Optional[str] = None) -> float:
    text = (
        out
        if out is not None
        else _run(["/usr/sbin/ioreg", "-c", "IOHIDSystem", "-d", "4"])
    )
    m = re.search(r'"HIDIdleTime"\s*=\s*(\d+)', text)
    return int(m.group(1)) / 1e9 if m else 0.0


def free_disk_gb(path: Path) -> float:
    return shutil.disk_usage(path).free / 1e9


@dataclass
class Preflight:
    ok: bool
    reasons: list[str] = field(default_factory=list)


def preflight(
    repo: Path,
    *,
    require_idle: bool = True,
    ledger: Optional[Ledger] = None,
    power: Callable[[], Optional[str]] = check_power,
    ram: Callable[[], float] = free_ram_gb,
    idle: Callable[[], float] = idle_seconds,
    disk: Callable[[Path], float] = free_disk_gb,
) -> Preflight:
    reasons: list[str] = []
    if stop_file().exists():
        reasons.append("the STOP switch is on (run: jarvis self-improve resume)")
    st = load_state()
    if st.get("breaker_tripped"):
        reasons.append(
            f"runs are paused, as {st.get('paused_because', 'they kept failing')} "
            "(read the last report, then run: jarvis self-improve resume)"
        )
    why = power()
    if why:
        reasons.append(why)
    if ram() < MIN_FREE_RAM_GB:
        reasons.append(f"less than {MIN_FREE_RAM_GB} GB of memory is free")
    if disk(Path(repo)) < MIN_FREE_DISK_GB:
        reasons.append(f"less than {MIN_FREE_DISK_GB} GB of disk is free")
    if require_idle and idle() < MIN_IDLE_S:
        reasons.append("the Mac is being used")
    try:
        if (ledger or Ledger()).remaining() < MIN_BUDGET_USD:
            reasons.append("the monthly budget is used up")
    except OSError:
        reasons.append("could not read the budget ledger")
    return Preflight(ok=not reasons, reasons=reasons)


@contextmanager
def run_lock() -> Iterator[None]:
    ensure_gate_dir()
    path = gate_dir() / "nightly.lock"
    with open(path, "a+") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RunBlocked("another self-improvement run is already going") from None
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def ran_today(now: Optional[datetime] = None) -> bool:
    """Whether a run has already been made in the last ``MIN_HOURS_BETWEEN``."""
    try:
        last = datetime.fromisoformat(load_state()["last_run"])
        hours = ((now or datetime.now(timezone.utc)) - last).total_seconds() / 3600
    except (KeyError, TypeError, ValueError):
        return False
    return 0 <= hours < MIN_HOURS_BETWEEN  # a clock set back must not block runs


def record_skip(reasons: list[str]) -> dict:
    """Remember why a run did not start, so that ``status`` can say so."""
    st = load_state()
    st["last_skip"] = datetime.now(timezone.utc).isoformat()
    st["last_skip_reasons"] = reasons
    st["skips_since_run"] = int(st.get("skips_since_run", 0)) + 1
    save_state(st)
    return st


def record_outcome(ok: bool, summary: str, *, empty: bool = False) -> dict:
    """Note how a run went. *empty*: it had work, but nothing was accepted."""
    st = load_state()
    now = datetime.now(timezone.utc).isoformat()
    st["last_run"] = now
    st["skips_since_run"] = 0
    if ok:
        st["consecutive_failures"] = 0
        st["empty_in_a_row"] = int(st.get("empty_in_a_row", 0)) + 1 if empty else 0
        if not empty:
            st["last_success"] = now
    else:
        st["consecutive_failures"] = int(st.get("consecutive_failures", 0)) + 1
    if st["consecutive_failures"] >= BREAKER_LIMIT:
        st["breaker_tripped"] = True
        st["paused_because"] = f"{BREAKER_LIMIT} in a row failed"
    elif st.get("empty_in_a_row", 0) >= EMPTY_LIMIT:
        st["breaker_tripped"] = True
        st["paused_because"] = f"{EMPTY_LIMIT} in a row brought nothing"
    save_state(st)
    reports = ensure_gate_dir() / "reports"
    reports.mkdir(exist_ok=True, mode=0o700)
    (reports / "latest-self-improve.txt").write_text(summary + "\n", encoding="utf-8")
    return st


# -- frozen gate copy and schedule --------------------------------------------
def frozen_dir(tag: str) -> Path:
    if not re.fullmatch(r"bootstrap-[0-9]{1,4}", tag):
        raise ValueError("the tag must look like bootstrap-<n>")
    return gate_dir() / f"gate-{tag}"


def freeze_gate(repo: Path, tag: str) -> Path:
    """Copy ``src/`` at *tag* into the gate folder. The nightly job runs that
    copy, so a change in the repo can never change the gate that judges it."""
    from openjarvis.selfimprove.snapshot import export_snapshot

    dest = frozen_dir(tag)
    if dest.exists():
        raise FileExistsError(f"{dest} already exists; frozen copies are never changed")
    ensure_gate_dir()
    snap = export_snapshot(Path(repo), ref=f"refs/tags/{tag}")
    try:
        dest.mkdir(mode=0o700)
        shutil.copytree(snap / "src", dest / "src")
        (dest / "pyproject.toml").write_bytes((snap / "pyproject.toml").read_bytes())
        for p in dest.rglob("*"):
            if p.is_file():
                os.chmod(p, 0o400)
    finally:
        shutil.rmtree(snap, ignore_errors=True)
    return dest


def plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def build_plist(repo: Path, frozen: Path, *, minute: int = 0) -> bytes:
    """A try every hour. ``nightly`` itself runs at most once a day.

    A single time of day would hardly ever work: at 03:00 the Mac is asleep, and
    when it wakes, someone is using it.
    """
    gate = gate_dir()
    logs = gate / "logs"
    data = {
        "Label": LABEL,
        "ProgramArguments": [
            # Awake while a run is going, and only then.
            "/usr/bin/caffeinate",
            "-i",
            sys.executable,
            "-m",
            "openjarvis.cli",
            "self-improve",
            "nightly",
            "--repo",
            str(Path(repo).resolve()),
        ],
        "EnvironmentVariables": {
            "PYTHONPATH": str(Path(frozen).resolve() / "src"),
            "JARVIS_GATE_DIR": str(gate),
            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin",
        },
        "WorkingDirectory": str(Path(repo).resolve()),
        "StartCalendarInterval": {"Minute": int(minute)},
        "RunAtLoad": False,
        "KeepAlive": False,
        "LowPriorityIO": True,
        "Nice": 10,
        "ProcessType": "Background",
        "StandardOutPath": str(logs / "nightly.out.log"),
        "StandardErrorPath": str(logs / "nightly.err.log"),
    }
    return plistlib.dumps(data)


def install_schedule(repo: Path, frozen: Path, *, minute: int = 0) -> Path:
    (gate_dir() / "logs").mkdir(parents=True, exist_ok=True, mode=0o700)
    path = plist_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(build_plist(repo, frozen, minute=minute))
    uid = os.getuid()
    subprocess.run(["launchctl", "bootout", f"gui/{uid}/{LABEL}"], capture_output=True)
    proc = subprocess.run(
        ["launchctl", "bootstrap", f"gui/{uid}", str(path)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"launchctl refused the schedule: {proc.stderr.strip()[:200]}"
        )
    return path


def schedule_state() -> str:
    """Whether the schedule can start. The owner may have switched it off in
    System Settings, which leaves its file in place."""
    if not plist_path().exists():
        return "not installed"
    found = subprocess.run(
        ["launchctl", "print", f"gui/{os.getuid()}/{LABEL}"], capture_output=True
    )
    if found.returncode == 0:
        return "on"
    return "switched off (System Settings > General > Login Items)"


def remove_schedule() -> bool:
    uid = os.getuid()
    subprocess.run(["launchctl", "bootout", f"gui/{uid}/{LABEL}"], capture_output=True)
    path = plist_path()
    if path.exists():
        path.unlink()
        return True
    return False
