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
