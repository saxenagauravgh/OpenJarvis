import sys
from pathlib import Path

import pytest

from openjarvis.selfimprove import sandbox as sb


def test_profile_is_deny_by_default(tmp_path):
    text = sb.build_profile(
        read=[tmp_path / "r"], read_write=[tmp_path / "w"], deny=[tmp_path / "d"]
    )
    assert text.startswith("(version 1)\n(deny default)")
    assert "(deny network*)" in text
    assert f'(subpath "{tmp_path / "w"}")' in text
    assert "network-outbound" not in text


def test_profile_rejects_unsafe_paths(tmp_path):
    with pytest.raises(ValueError):
        sb.build_profile(read=[Path('/x") (allow default')], read_write=[])


def test_profile_connect_ports_only_localhost():
    text = sb.build_profile(read=[], read_write=[], connect_ports=[9999])
    assert '(allow network-outbound (remote ip "localhost:9999"))' in text


needs_sandbox = pytest.mark.skipif(
    sys.platform != "darwin" or not Path(sb.SANDBOX_EXEC).exists(),
    reason="sandbox-exec is macOS only",
)


@needs_sandbox
def test_canaries_all_denied(tmp_path):
    code = tmp_path / "code"
    (code / "src").mkdir(parents=True)
    box = sb.Sandbox(code_roots=[code])
    try:
        assert sb.canary_check(box) == []
        res = box.run([sys.executable, "-c", "print('hello')"])
        assert res.returncode == 0 and "hello" in res.output
        res = box.run(
            [sys.executable, "-c", f"open({str(code / 'src' / 'x.py')!r}, 'w')"]
        )
        assert res.returncode != 0
    finally:
        box.cleanup()
    assert not box.tmp.exists()


@needs_sandbox
def test_timeout_kills(tmp_path):
    box = sb.Sandbox(code_roots=[tmp_path])
    try:
        res = box.run([sys.executable, "-c", "import time; time.sleep(30)"], timeout=1)
        assert res.timed_out
    finally:
        box.cleanup()
