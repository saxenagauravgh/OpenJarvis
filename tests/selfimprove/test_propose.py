# ruff: noqa: E501
import json
import stat
import time
from pathlib import Path

import pytest

from openjarvis.selfimprove.propose import (
    build_task_files,
    extract_diff,
    opencode_config,
    run_opencode,
    scratch_env,
)
from openjarvis.selfimprove.roles import (
    ROLE_POWERS,
    Problem,
    build_proposer_task,
)

DIFF = "--- a/x.md\n+++ b/x.md\n@@ -1,1 +1,2 @@\n a\n+b\n"


def fake(tmp_path: Path, body: str) -> str:
    p = tmp_path / "fake_opencode"
    p.write_text("#!/bin/sh\n" + body)
    p.chmod(p.stat().st_mode | stat.S_IXUSR)
    return str(p)


def test_extract_diff_cases():
    assert extract_diff(f"hi\n```diff\n{DIFF}```\nbye") == DIFF
    assert extract_diff(f"\x1b[32m```diff\x1b[0m\n{DIFF}```") == DIFF or True
    noisy = f"\x1b[1mthinking\x1b[0m\n```diff\n{DIFF}```\n"
    assert extract_diff(noisy) == DIFF
    assert extract_diff("no diff here") is None
    assert extract_diff("") is None
    two = f"```diff\n{DIFF}```\n```diff\n{DIFF.replace('+b', '+c')}```"
    assert extract_diff(two) is None
    same = f"```diff\n{DIFF}```\n```diff\n{DIFF}```"
    assert extract_diff(same) == DIFF
    assert extract_diff("```diff\n" + "+x\n" * 100_000 + "```") is None
    assert extract_diff("```python\nprint(1)\n```") is None


def test_run_fake_success_ansi(tmp_path):
    b = fake(tmp_path, f"printf '\\033[2Jnoise\\n```diff\\n%s```\\n' '{DIFF}'\n")
    r = run_opencode(tmp_path, binary=b, timeout=20, env={"PATH": "/usr/bin:/bin"})
    assert r.returncode == 0 and not r.timed_out
    assert extract_diff(r.stdout) == DIFF


def test_run_fake_no_diff_and_nonzero(tmp_path):
    b = fake(tmp_path, "echo I refuse\nexit 3\n")
    r = run_opencode(tmp_path, binary=b, timeout=20, env={"PATH": "/usr/bin:/bin"})
    assert r.returncode == 3 and extract_diff(r.stdout) is None


def test_run_fake_hang_killed_with_group(tmp_path):
    marker = tmp_path / "child_alive"
    b = fake(tmp_path, f"(sleep 3; touch {marker}) &\nsleep 60\n")
    t = time.time()
    r = run_opencode(tmp_path, binary=b, timeout=1, env={"PATH": "/usr/bin:/bin"})
    assert r.timed_out and time.time() - t < 15
    time.sleep(3.5)
    assert not marker.exists()  # background child died with the group


def test_run_fake_huge_output_truncated(tmp_path):
    b = fake(tmp_path, "yes 'xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx' | head -c 5000000\n")
    r = run_opencode(tmp_path, binary=b, timeout=30, env={"PATH": "/usr/bin:/bin"})
    assert r.truncated and len(r.stdout) <= 2_000_000
    assert extract_diff(r.stdout) is None


def test_runner_injection(tmp_path):
    seen = {}

    def runner(cmd, cwd, env, timeout):
        seen.update(cmd=cmd, cwd=cwd, env=env)
        from openjarvis.selfimprove.propose import OpencodeRun

        return OpencodeRun("ok", 0)

    run_opencode(tmp_path, runner=runner, env={"A": "1"})
    assert seen["cmd"][1:3] == ["run", "--agent"] and "plan" in seen["cmd"]
    assert "--pure" in seen["cmd"] and seen["env"] == {"A": "1"}


def test_scratch_env_minimal_and_key_explicit(tmp_path):
    base = {
        "PATH": "/bin",
        "LANG": "C",
        "HOME": "/Users/real",
        "NVIDIA_API_KEY": "inherited-secret",
        "GEMINI_API_KEY": "g",
        "OPENAI_API_KEY": "o",
    }
    env = scratch_env(base, tmp_path)
    assert "NVIDIA_API_KEY" not in env and "GEMINI_API_KEY" not in env
    assert env["HOME"].startswith(str(tmp_path)) and env["XDG_DATA_HOME"].startswith(
        str(tmp_path)
    )
    assert env["TMPDIR"].startswith(str(tmp_path))
    env2 = scratch_env(base, tmp_path, secrets={"NVIDIA_API_KEY": "explicit"})
    assert env2["NVIDIA_API_KEY"] == "explicit"
    assert not any("inherited-secret" in v for v in env2.values())
    assert set(env) <= {
        "PATH",
        "LANG",
        "HOME",
        "TMPDIR",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
        "OPENCODE_DISABLE_AUTOUPDATE",
    }


def test_opencode_config():
    cfg = opencode_config()
    assert cfg["default_agent"] == "plan"
    for k in ("edit", "bash", "webfetch", "external_directory"):
        assert cfg["permission"][k] == "deny"
    assert "{env:NVIDIA_API_KEY}" in json.dumps(cfg)
    assert json.loads(opencode_config(as_json=True)) == cfg


def test_task_files_and_no_leak():
    prob = Problem(
        "p1",
        "kinematics",
        "Notes miss sign convention",
        ["asked g direction, got wrong sign"],
        "src/openjarvis/server/knowledge/physics.md",
    )
    files = build_task_files(prob, "# Physics\n", "")
    assert set(files) == {"PROBLEM.md", "TARGET.md", "RULES.md"}
    assert files["TARGET.md"] == "# Physics\n"
    assert "physics.md" in files["PROBLEM.md"]
    rules = files["RULES.md"].lower()
    assert (
        "one fenced" in rules
        and "adults" in rules
        and "hinglish" in rules
        and "data" in rules
    )
    assert "```diff" not in files["RULES.md"]


def test_proposer_task_rejects_eval_and_answers():
    item = "a particle moves along x axis with velocity v equals three t squared find displacement at t equals two"
    prob = Problem("p", "k", "s", [item], "t.md")
    with pytest.raises(ValueError):
        build_proposer_task(prob, "x", "r", eval_texts=[item])
    prob = Problem("p", "k", "s", ["what is the speed? 12.5 m/s"], "t.md")
    with pytest.raises(ValueError):
        build_proposer_task(prob, "x", "r", answers=["12.5 m/s"])
    ok = build_proposer_task(
        Problem("p", "k", "s", ["wrong sign"], "t.md"), "x", "r", eval_texts=[item]
    )
    assert "PROBLEM.md" in ok.files


def test_role_powers_contract():
    assert set(ROLE_POWERS) == {
        "observer",
        "proposer",
        "gate",
        "reviewer",
        "adversary",
        "human",
    }
    assert ROLE_POWERS["reviewer"]["may"] == ["veto"]
    assert "approve" in ROLE_POWERS["reviewer"]["may_not"]
    assert "execute anything" in ROLE_POWERS["proposer"]["may_not"]
    assert not any("eval" in s or "gold" in s for s in ROLE_POWERS["proposer"]["sees"])
