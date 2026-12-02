"""``jarvis report-card`` — grade the tutor on fresh parametric questions."""

from __future__ import annotations

import json
import random
import sys
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path

import click

from openjarvis.selfimprove.gate_dir import (
    GateConfigError,
    ensure_gate_dir,
    gate_dir,
    thresholds,
)
from openjarvis.selfimprove.ledger import Ledger

EXIT_BUDGET = 2
EXIT_CONFIG = 3


def _read_key_file(path: Path) -> str:

    try:
        st = path.stat()
    except OSError:
        raise GateConfigError(f"Cannot read {path}.") from None
    if st.st_mode & 0o077:
        raise GateConfigError(f"{path} is readable by others. Run: chmod 600 {path}")
    text = path.read_text(encoding="utf-8").strip()
    if "=" in text:
        text = text.partition("=")[2].strip().strip("\"'")
    if not text:
        raise GateConfigError(f"{path} is empty.")
    return text


@click.command("report-card")
@click.option("--base-url", default=None, help="Use an already running server.")
@click.option(
    "--start-server/--no-start-server",
    default=None,
    help="Start a throwaway test server (default without --base-url).",
)
@click.option(
    "--key-file",
    type=click.Path(path_type=Path),
    default=None,
    help="File holding the API key of --base-url (mode 600).",
)
@click.option("--seed", type=int, default=None, help="Question seed (random, printed).")
@click.option("--count", type=int, default=90, show_default=True)
@click.option("--model", default="gemini-3.5-flash-lite", show_default=True)
@click.option(
    "--out",
    type=click.Path(path_type=Path),
    default=None,
    help="Where to save the JSON report.",
)
@click.option(
    "--baseline",
    type=click.Path(exists=True, path_type=Path),
    default=None,
    help="An earlier report to compare with.",
)
@click.option("--no-regression", is_flag=True, help="Skip the past-bug checks.")
@click.option("--cap-usd", type=float, default=None, help="Monthly spend cap.")
@click.option("--port", type=int, default=8100, show_default=True)
def report_card(
    base_url,
    start_server,
    key_file,
    seed,
    count,
    model,
    out,
    baseline,
    no_regression,
    cap_usd,
    port,
) -> None:  # noqa: ANN001
    """Ask the tutor fresh questions and print a plain-language report."""
    from openjarvis.evals.backends.tutor_http import TutorHTTPBackend
    from openjarvis.evals.report_card import (
        managed_server,
        render_report,
        run_report_card,
        save_result,
    )

    try:
        ensure_gate_dir()
        if base_url and start_server:
            raise GateConfigError("Use either --base-url or --start-server, not both.")
        if not base_url:
            start_server = True
        api_key = ""
        if base_url:
            if not key_file:
                raise GateConfigError(
                    "With --base-url, give --key-file with that server's API key "
                    "(chmod 600)."
                )
            api_key = _read_key_file(key_file)
        server_cm = (
            managed_server(port=port, model=model) if start_server else nullcontext()
        )
        base_result = None
        if baseline:
            base_result = json.loads(Path(baseline).read_text(encoding="utf-8"))
        if seed is None:
            seed = random.SystemRandom().randrange(1, 10**6)
        click.echo(f"Seed: {seed}")
        ledger = Ledger(cap_usd=cap_usd)
        with server_cm as info:
            if info is not None:
                base_url, api_key = info.base_url, info.api_key
            backend = TutorHTTPBackend(base_url, api_key, model)

            def progress(done: int, total: int, label: str) -> None:
                if done % 10 == 0 or done == total:
                    click.echo(f"  {done}/{total} asked", err=True)

            try:
                result = run_report_card(
                    backend,
                    seed=seed,
                    count=count,
                    regression=not no_regression,
                    ledger=ledger,
                    progress=progress,
                )
            finally:
                backend.close()
    except GateConfigError as exc:
        click.echo(str(exc), err=True)
        if "eval.env" in str(exc) or "GEMINI" in str(exc):
            click.echo(
                f"Add your own Gemini key to {gate_dir() / 'eval.env'} as "
                f"{'GEMINI_API_KEY'}=... then chmod 600.",
                err=True,
            )
        sys.exit(EXIT_CONFIG)
    except RuntimeError as exc:
        click.echo(f"Could not run the test server: {exc}", err=True)
        sys.exit(EXIT_CONFIG)

    target = out or gate_dir() / "reports" / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    save_result(result, target)
    click.echo(render_report(result, thresholds(), base_result))
    click.echo(f"Saved: {target}")
    if result.get("stopped_early") and result.get("completed", 0) < count:
        sys.exit(EXIT_BUDGET)


__all__ = ["report_card"]
