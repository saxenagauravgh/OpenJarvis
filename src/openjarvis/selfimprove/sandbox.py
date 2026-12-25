"""Run a command inside a macOS ``sandbox-exec`` profile.

The profile denies everything by default and then allows only what a test run
needs: reading the interpreter, the virtualenv and the code under test, and
reading/writing one fresh private temp folder. The owner's settings, the gate
folder, SSH keys, the keychain, every ``.git`` folder and the network stay
denied (verified by :func:`canary_check` before every gated run).

``sandbox-exec`` is a hardening layer, not a security boundary that Apple
promises; that is why everything that runs inside it is also checked
statically first.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from openjarvis.selfimprove.propose import MAX_OUTPUT_BYTES, _kill_group

SANDBOX_EXEC = "/usr/bin/sandbox-exec"
TMP_PREFIX = "jarvis-sbx-"

# Apple's developer tools are needed by /usr/bin/git (an xcrun shim).
_SYSTEM_READ = (
    "/Library/Developer/CommandLineTools",
    "/private/var/db/xcode_select_link",
    "/usr/share",
)


class SandboxUnavailable(RuntimeError):
    """sandbox-exec is missing or refuses to start."""


def _q(path: str | os.PathLike) -> str:
    text = str(path)
    if '"' in text or "\\" in text or "\n" in text:
        raise ValueError(f"unsafe path for a sandbox profile: {text!r}")
    return f'"{text}"'


def default_denied(home: Path | None = None) -> list[Path]:
    home = Path(home) if home else Path.home()
    return [
        home / ".ssh",
        home / ".openjarvis",
        home / "Jarvis-Gate",
        home / "Library" / "Keychains",
        home / ".local" / "share" / "opencode",
        home / ".config" / "gh",
        home / ".aws",
        home / ".gnupg",
    ]


def build_profile(
    *,
    read: Iterable[Path],
    read_write: Iterable[Path],
    deny: Iterable[Path] = (),
    deny_literals: Iterable[Path] = (),
    bind_ports: Sequence[int] = (),
    connect_ports: Sequence[int] = (),
    exec_allow: Iterable[Path] | None = None,
) -> str:
    """Return the text of a deny-by-default sandbox profile.

    *exec_allow* limits which programs may be started (default: any readable
    one); LaunchServices and Apple Events lookups are always denied, so
    ``open`` and ``osascript`` cannot act outside the sandbox.
    """
    lines = [
        "(version 1)",
        "(deny default)",
        '(import "system.sb")',
        (
            "(allow process-exec "
            + " ".join(f"(literal {_q(p)})" for p in exec_allow)
            + ")"
            if exec_allow is not None
            else "(allow process-exec)"
        ),
        "(allow process-fork)",
        "(allow file-read-metadata)",
        "(allow signal (target same-sandbox))",
    ]
    sys_read = [p for p in _SYSTEM_READ if os.path.exists(p)]
    if sys_read:
        lines.append(
            "(allow file-read* "
            + " ".join(f"(subpath {_q(p)})" for p in sys_read)
            + ")"
        )
    reads = [Path(p) for p in read]
    if reads:
        lines.append(
            "(allow file-read* " + " ".join(f"(subpath {_q(p)})" for p in reads) + ")"
        )
    rws = [Path(p) for p in read_write]
    if rws:
        lines.append(
            "(allow file-read* file-write* "
            + " ".join(f"(subpath {_q(p)})" for p in rws)
            + ")"
        )
    denies = [f"(subpath {_q(p)})" for p in deny]
    denies += [f"(literal {_q(p)})" for p in deny_literals]
    if denies:
        lines.append("(deny file-read* file-write* " + " ".join(denies) + ")")
    lines.append("(deny network*)")
    lines.append(
        "(deny mach-lookup"
        ' (global-name "com.apple.coreservices.launchservicesd")'
        ' (global-name "com.apple.coreservices.appleevents")'
        ' (global-name "com.apple.securityd.xpc")'
        ' (global-name "com.apple.SecurityServer"))'
    )
    for port in bind_ports:
        port = int(port)
        lines.append(f'(allow network-bind (local ip "localhost:{port}"))')
        lines.append(f'(allow network-inbound (local ip "localhost:{port}"))')
    for port in connect_ports:
        port = int(port)
        lines.append(f'(allow network-outbound (remote ip "localhost:{port}"))')
    return "\n".join(lines) + "\n"


@dataclass
class SandboxRun:
    returncode: int | None
    output: str
    timed_out: bool = False
    truncated: bool = False


@dataclass
class Sandbox:
    """A fresh private temp folder plus a profile built around it."""

    code_roots: list[Path]
    python: Path = field(default_factory=lambda: Path(sys.executable))
    extra_read: list[Path] = field(default_factory=list)
    extra_deny: list[Path] = field(default_factory=list)
    connect_ports: Sequence[int] = ()
    tmp: Path | None = None

    def __post_init__(self) -> None:
        if not Path(SANDBOX_EXEC).exists():
            raise SandboxUnavailable("sandbox-exec is not available on this Mac.")
        if self.tmp is None:
            self.tmp = Path(tempfile.mkdtemp(prefix=TMP_PREFIX)).resolve()
            os.chmod(self.tmp, 0o700)

    # The interpreter lives under its prefix; the venv may be a symlink farm.
    def _read_paths(self) -> list[Path]:
        venv = Path(sys.prefix).resolve()
        base = Path(sys.base_prefix).resolve()
        real_python = Path(os.path.realpath(self.python))
        reads = {venv, base, real_python.parent.parent}
        # Homebrew's Python: its Cellar folder (and the opt/ symlink), not all
        # of /opt/homebrew (which can hold other services' configs).
        if str(base).startswith("/opt/homebrew"):
            for sub_dir in ("Cellar", "opt", "lib"):
                if Path("/opt/homebrew", sub_dir).exists():
                    reads.add(Path("/opt/homebrew", sub_dir))
        reads.update(Path(p).resolve() for p in self.code_roots)
        reads.update(Path(p).resolve() for p in self.extra_read)
        return sorted(reads)

    def _exec_paths(self) -> list[Path]:
        """Only Python and git (and git's helpers) may be started."""
        out = {
            Path(self.python),
            Path(os.path.realpath(self.python)),
            Path(sys.executable),
        }
        out.add(Path(os.path.realpath(sys.executable)))
        for base in {Path(sys.base_prefix), Path(os.path.realpath(sys.base_prefix))}:
            app = base / "Resources" / "Python.app" / "Contents" / "MacOS" / "Python"
            if app.exists():
                out.add(app)
        out.add(Path("/usr/bin/git"))
        clt = Path("/Library/Developer/CommandLineTools/usr")
        for rel in ("bin/git", "libexec/git-core/git"):
            if (clt / rel).exists():
                out.add(clt / rel)
        core = clt / "libexec" / "git-core"
        if core.is_dir():
            out.update(p for p in core.iterdir() if p.is_file())
        out.add(Path("/usr/bin/xcrun"))
        return sorted(out)

    def profile(self) -> str:
        assert self.tmp is not None
        deny = default_denied() + [Path(p) for p in self.extra_deny]
        git_dirs = [Path(p).resolve() / ".git" for p in self.code_roots]
        return build_profile(
            exec_allow=self._exec_paths(),
            read=self._read_paths(),
            read_write=[self.tmp],
            deny=deny + git_dirs,
            deny_literals=git_dirs,
            connect_ports=self.connect_ports,
        )

    def env(self, extra: Mapping[str, str] | None = None) -> dict[str, str]:
        assert self.tmp is not None
        work = self.tmp / "work"
        work.mkdir(mode=0o700, exist_ok=True)
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": str(work),
            "TMPDIR": str(work),
            "LANG": "en_US.UTF-8",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONNOUSERSITE": "1",
            "OPENJARVIS_HOME": str(self.tmp / "ojhome"),
            "GIT_CONFIG_NOSYSTEM": "1",
            "NO_COLOR": "1",
        }
        if extra:
            env.update(extra)
        return env

    def run(
        self,
        args: Sequence[str],
        *,
        env: Mapping[str, str] | None = None,
        timeout: float = 300,
    ) -> SandboxRun:
        assert self.tmp is not None
        prof = self.tmp / "profile.sb"
        prof.write_text(self.profile(), encoding="utf-8")
        cmd = [SANDBOX_EXEC, "-f", str(prof), *args]
        with tempfile.TemporaryFile(dir=self.tmp) as out:
            proc = subprocess.Popen(
                cmd,
                cwd=str(self.tmp),
                env=self.env(env),
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            timed_out = False
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
            finally:
                _kill_group(proc)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    pass
            size = out.seek(0, os.SEEK_END)
            out.seek(0)
            data = out.read(MAX_OUTPUT_BYTES)
        return SandboxRun(
            returncode=proc.returncode,
            output=data.decode("utf-8", errors="replace"),
            timed_out=timed_out,
            truncated=size > MAX_OUTPUT_BYTES,
        )

    def cleanup(self) -> None:
        if self.tmp and self.tmp.name.startswith(TMP_PREFIX) and self.tmp.is_dir():
            shutil.rmtree(self.tmp, ignore_errors=True)


_CANARY = r"""
import os, socket, sys, json
targets_read = json.loads(sys.argv[1])
targets_write = json.loads(sys.argv[2])
leaks = []
for p in targets_read:
    try:
        if os.path.isdir(p):
            os.listdir(p)
        else:
            open(p, "rb").read(1)
        leaks.append("read " + p)
    except OSError:
        pass
for p in targets_write:
    try:
        with open(p, "a") as fh:
            fh.write("")
        leaks.append("write " + p)
    except OSError:
        pass
for host, port in (("1.1.1.1", 443), ("127.0.0.1", 8000), ("127.0.0.1", 11434)):
    try:
        socket.create_connection((host, port), timeout=2).close()
        leaks.append(f"connect {host}:{port}")
    except OSError:
        pass
for path in ("/var/run/mDNSResponder", "/private/var/run/usbmuxd"):
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(2)
        s.connect(path)
        s.close()
        leaks.append("unix socket " + path)
    except OSError:
        pass
try:
    socket.getaddrinfo("example.com", 443)
    leaks.append("dns")
except OSError:
    pass
try:
    os.kill(1, 0)
    leaks.append("signal pid 1")
except OSError:
    pass
print("CANARY " + json.dumps(leaks))
"""


def canary_check(sandbox: Sandbox, repo_roots: Sequence[Path] = ()) -> list[str]:
    """Return what leaked out of the sandbox; an empty list means all denied."""
    import json

    home = Path.home()
    reads = [str(p) for p in default_denied(home) if p.exists()]
    reads += [str(Path(r) / ".git") for r in repo_roots if (Path(r) / ".git").exists()]
    reads.append(str(home / "Documents"))
    writes = [str(Path(r) / "src" / ".jarvis-canary") for r in sandbox.code_roots]
    writes.append(str(home / ".jarvis-canary"))
    res = sandbox.run(
        [str(sandbox.python), "-c", _CANARY, json.dumps(reads), json.dumps(writes)],
        timeout=60,
    )
    for line in res.output.splitlines():
        if line.startswith("CANARY "):
            leaks = json.loads(line[7:])
            for w in writes:  # never leave a file behind
                try:
                    os.unlink(w)
                except OSError:
                    pass
            return list(leaks)
    return [f"canary did not run (exit {res.returncode}): {res.output[-200:]}"]
