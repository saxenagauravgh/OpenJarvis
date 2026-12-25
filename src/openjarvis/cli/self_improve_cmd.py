"""``jarvis self-improve`` — propose one study-note change, test it, ask the owner.

Runs only when the owner types it. Approving creates a LOCAL branch; nothing is
ever pushed or merged.
"""

from __future__ import annotations

import json
import random
import subprocess
import sys
from pathlib import Path
from typing import Optional

import click

from openjarvis.selfimprove.gate_dir import GateConfigError
from openjarvis.selfimprove.ledger import BudgetExceeded
from openjarvis.selfimprove.propose import DEFAULT_MODEL as DEFAULT_PROPOSER
from openjarvis.selfimprove.session import SessionStore, render_for_human
from openjarvis.selfimprove.test_writer import DEFAULT_WRITER_MODEL

EXIT_BUDGET = 2
EXIT_CONFIG = 3

_CONFIG_HELP = (
    "Setup needed. Create ~/Jarvis-Gate/eval.env containing GEMINI_API_KEY=... and "
    "~/Jarvis-Gate/proposer.env containing NVIDIA_API_KEY=..., then run "
    "chmod 600 on each file."
)


def _repo_root() -> Path:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            check=True,
        ).stdout.strip()
        return Path(out)
    except (OSError, subprocess.CalledProcessError):
        raise click.ClickException(
            "Run this inside the OpenJarvis repository."
        ) from None


def _store() -> SessionStore:
    return SessionStore()


def _fail(message: str, code: int) -> None:
    click.echo(message, err=True)
    sys.exit(code)


def _load(store: SessionStore, session_id: str):
    try:
        return store.load(session_id)
    except (KeyError, ValueError) as exc:
        raise click.ClickException(str(exc.args[0] if exc.args else exc)) from None


@click.group("self-improve")
def self_improve() -> None:
    """Let Jarvis propose a small study-note fix, test it, and ask you.

    Nothing runs unless you type it. Nothing is pushed or merged.
    """


@self_improve.command("propose")
@click.option(
    "--report",
    "report_path",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="A saved report-card JSON file.",
)
@click.option("--problem", "problem_id", default=None, help="Problem id to work on.")
@click.option("--seed", type=int, default=None, help="Question seed (random, printed).")
@click.option("--count", type=int, default=90, show_default=True)
@click.option("--model", default="gemini-3.5-flash-lite", show_default=True)
@click.option("--port", type=int, default=8100, show_default=True)
@click.option("--proposer-model", default=DEFAULT_PROPOSER, show_default=True)
def propose_cmd(
    report_path: Path,
    problem_id: Optional[str],
    seed: Optional[int],
    count: int,
    model: str,
    port: int,
    proposer_model: str,
) -> None:
    """Pick a problem from a report card, propose a fix, test it, and show it."""
    from openjarvis.selfimprove.ledger import Ledger
    from openjarvis.selfimprove.workflow import (
        WorkflowError,
        gemini_reviewer_ask,
        propose_and_test,
    )

    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise click.ClickException(f"{report_path} is not a readable report card.")
    if seed is None:
        seed = random.SystemRandom().randrange(1, 10**6)
        click.echo(f"Seed: {seed}")
    store = _store()
    try:
        session = propose_and_test(
            _repo_root(),
            report,
            problem_id=problem_id,
            seed=seed,
            count=count,
            model=model,
            port=port,
            proposer_model=proposer_model,
            ask_reviewer=gemini_reviewer_ask(),
            store=store,
            ledger=Ledger(),
        )
    except BudgetExceeded as exc:
        _fail(str(exc), EXIT_BUDGET)
    except GateConfigError as exc:
        _fail(f"{exc}\n{_CONFIG_HELP}", EXIT_CONFIG)
    except WorkflowError as exc:
        raise click.ClickException(str(exc)) from None
    click.echo(render_for_human(session))


@self_improve.command("show")
@click.argument("session_id")
@click.option("--show-diff", is_flag=True, help="Also print the exact text change.")
def show_cmd(session_id: str, show_diff: bool) -> None:
    """Show a session in plain language."""
    click.echo(render_for_human(_load(_store(), session_id), show_diff=show_diff))


@self_improve.command("approve")
@click.argument("session_id")
@click.option("--yes", is_flag=True, help="Do not ask for confirmation.")
def approve_cmd(session_id: str, yes: bool) -> None:
    """Create a LOCAL branch with the tested change. Nothing is pushed."""
    from openjarvis.selfimprove.workflow import WorkflowError, approve

    store = _store()
    _load(store, session_id)
    if not yes and not click.confirm(
        "Create a local branch with this change? Nothing is pushed or merged.",
        default=False,
    ):
        click.echo("Nothing was done.")
        return
    try:
        branch = approve(session_id, _repo_root(), store)
    except WorkflowError as exc:
        raise click.ClickException(str(exc)) from None
    except RuntimeError as exc:
        raise click.ClickException(f"Could not create the branch: {exc}") from None
    click.echo(f"Created local branch {branch}. Nothing was pushed or merged.")
    rollback = store.load(session_id).rollback
    if rollback:
        click.echo("\nHow to undo it:\n" + rollback)


@self_improve.command("reject")
@click.argument("session_id")
@click.option("--note", default="", help="Why (kept with the session).")
def reject_cmd(session_id: str, note: str) -> None:
    """Reject a session. Nothing changes in the repository."""
    from openjarvis.selfimprove.workflow import WorkflowError, reject

    store = _store()
    _load(store, session_id)
    try:
        reject(session_id, store, note)
    except WorkflowError as exc:
        raise click.ClickException(str(exc)) from None
    click.echo(f"Rejected {session_id}. Nothing was changed.")


@self_improve.command("list")
def list_cmd() -> None:
    """List past sessions."""
    sessions = _store().list()
    if not sessions:
        click.echo("No sessions yet. Start one with: jarvis self-improve propose")
        return
    for s in sessions:
        topic = (s.problem or {}).get("topic", "?")
        click.echo(f"{s.session_id}  {s.status.replace('_', ' '):<15} {topic}")


# -- autonomy level R1: Jarvis writes its own tests --------------------------


def _writer_ask(model: str):
    from openjarvis.selfimprove.gate_dir import read_env_file
    from openjarvis.selfimprove.test_writer import nvidia_ask, ollama_ask

    if model.startswith("ollama:"):
        return ollama_ask(model.split(":", 1)[1])

    key = read_env_file("proposer.env").get("NVIDIA_API_KEY", "")
    if not key:
        raise GateConfigError("proposer.env has no NVIDIA_API_KEY.")
    return nvidia_ask(key, model=model)


def _run_cycle(repo: Path, model: str, max_targets: int):
    from openjarvis.selfimprove.cycle import run_test_cycle

    return run_test_cycle(
        repo,
        _writer_ask(model),
        max_targets=max_targets,
        free_writer=model.startswith("ollama:"),
    )


@self_improve.command("tests-cycle")
@click.option("--repo", type=click.Path(file_okay=False, path_type=Path), default=None)
@click.option("--writer-model", default=DEFAULT_WRITER_MODEL, show_default=True)
@click.option("--max-targets", type=int, default=2, show_default=True)
def tests_cycle_cmd(repo: Optional[Path], writer_model: str, max_targets: int) -> None:
    """Run one cycle now: Jarvis writes tests for untested code.

    Accepted tests go to the local jarvis/auto branch only.
    """
    from openjarvis.selfimprove.nightly import RunBlocked, record_outcome, run_lock

    root = repo or _repo_root()
    try:
        with run_lock():
            report = _run_cycle(root, writer_model, max_targets)
    except RunBlocked as exc:
        raise click.ClickException(str(exc)) from None
    except GateConfigError as exc:
        _fail(f"{exc}\n{_CONFIG_HELP}", EXIT_CONFIG)
    record_outcome(report.ok, report.summary(), empty=report.empty)
    click.echo(report.summary())


@self_improve.command("nightly")
@click.option("--repo", type=click.Path(file_okay=False, path_type=Path), required=True)
@click.option("--writer-model", default=DEFAULT_WRITER_MODEL, show_default=True)
@click.option("--no-idle-check", is_flag=True, help="Run even if the Mac is in use.")
def nightly_cmd(repo: Path, writer_model: str, no_idle_check: bool) -> None:
    """Used by the schedule: safety checks, then one tests cycle a day."""
    from openjarvis.selfimprove.nightly import (
        RunBlocked,
        preflight,
        ran_today,
        record_outcome,
        record_skip,
        run_lock,
    )

    if ran_today():
        return  # the schedule tries every hour
    pf = preflight(repo, require_idle=not no_idle_check)
    if not pf.ok:
        record_skip(pf.reasons)
        click.echo("Not now: " + "; ".join(pf.reasons))
        return
    try:
        with run_lock():
            report = _run_cycle(repo, writer_model, 2)
    except RunBlocked as exc:
        click.echo(f"Skipped: {exc}")
        return
    except GateConfigError as exc:
        record_outcome(False, f"Setup needed: {exc}")
        click.echo(f"Setup needed: {exc}")
        return
    st = record_outcome(report.ok, report.summary(), empty=report.empty)
    click.echo(report.summary())
    if st.get("breaker_tripped"):
        click.echo(f"Runs are paused, as {st['paused_because']}, until you resume.")


@self_improve.command("stop")
def stop_cmd() -> None:
    """Stop switch: no self-improvement run starts until you resume."""
    from openjarvis.selfimprove.nightly import stop

    click.echo(f"Stopped. ({stop()} exists.) Resume with: jarvis self-improve resume")


@self_improve.command("resume")
def resume_cmd() -> None:
    """Turn the stop switch off and reset the failure counter."""
    from openjarvis.selfimprove.nightly import resume

    resume()
    click.echo("Resumed. The next scheduled run may start.")


@self_improve.command("status")
def status_cmd() -> None:
    """Plain summary: switch, schedule, budget, last run, jarvis/auto tests."""
    from openjarvis.selfimprove.auto_branch import AUTO_BRANCH, auto_files
    from openjarvis.selfimprove.gate_dir import gate_dir
    from openjarvis.selfimprove.ledger import Ledger
    from openjarvis.selfimprove.nightly import load_state, plist_path, stop_file

    st = load_state()
    led = Ledger()
    click.echo(f"Stop switch:  {'ON' if stop_file().exists() else 'off'}")
    click.echo(
        f"Paused:       {'yes' if st.get('breaker_tripped') else 'no'}"
        f" ({st.get('consecutive_failures', 0)} failed and "
        f"{st.get('empty_in_a_row', 0)} brought nothing in a row)"
    )
    click.echo(
        f"Schedule:     {'installed' if plist_path().exists() else 'not installed'}"
    )
    click.echo(f"Budget:       ${led.spent():.2f} of ${led.cap:.2f} this month")
    click.echo(f"Last run:     {st.get('last_run', 'never')}")
    if st.get("skips_since_run"):
        click.echo(
            f"Tried {st['skips_since_run']} time(s) since then, but: "
            + "; ".join(st.get("last_skip_reasons", []))
        )
    try:
        files = auto_files(_repo_root())
    except click.ClickException:
        files = []
    click.echo(f"{AUTO_BRANCH}: {len(files)} auto test file(s)")
    latest = gate_dir() / "reports" / "latest-self-improve.txt"
    if latest.exists():
        click.echo("\n" + latest.read_text(encoding="utf-8"))


@self_improve.command("freeze-gate")
@click.argument("tag")
def freeze_gate_cmd(tag: str) -> None:
    """Copy the code at git tag TAG (e.g. bootstrap-1) into the gate folder."""
    from openjarvis.selfimprove.nightly import freeze_gate

    try:
        dest = freeze_gate(_repo_root(), tag)
    except (ValueError, FileExistsError, RuntimeError) as exc:
        raise click.ClickException(str(exc)) from None
    click.echo(f"Frozen gate copy at {dest}")


@self_improve.command("schedule")
@click.argument("tag")
@click.option("--yes", is_flag=True, help="Do not ask for confirmation.")
def schedule_cmd(tag: str, yes: bool) -> None:
    """Run one tests cycle a day, using the frozen gate copy for TAG."""
    from openjarvis.selfimprove.nightly import frozen_dir, install_schedule

    frozen = frozen_dir(tag)
    if not (frozen / "src").is_dir():
        raise click.ClickException(f"Run first: jarvis self-improve freeze-gate {tag}")
    if not yes and not click.confirm(
        "Let Jarvis run once a day, when this Mac is plugged in and nobody uses it?",
        default=False,
    ):
        click.echo("Nothing was done.")
        return
    path = install_schedule(_repo_root(), frozen)
    click.echo(f"Installed {path}. Stop any time: jarvis self-improve stop")


@self_improve.command("unschedule")
def unschedule_cmd() -> None:
    """Remove the nightly schedule."""
    from openjarvis.selfimprove.nightly import remove_schedule

    click.echo("Removed." if remove_schedule() else "No schedule was installed.")
