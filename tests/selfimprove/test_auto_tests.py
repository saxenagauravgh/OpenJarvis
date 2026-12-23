import pytest

from openjarvis.selfimprove.auto_tests import check_test_source, target_test_path

MOD = "openjarvis.agents.hybrid._prices"
REL = "tests/auto/test_agents_hybrid_prices.py"

GOOD = '''"""Auto tests."""
import math
import pytest
from openjarvis.agents.hybrid._prices import cost

LIMIT = 3


@pytest.fixture
def model():
    return "gpt-5"


@pytest.mark.parametrize("a,b", [(1, 2), (3, 4)])
def test_cost(model, a, b, tmp_path, monkeypatch):
    (tmp_path / "x").write_text("ok")
    assert math.isclose(cost(model, 0, 0), 0.0)
'''


def check(src, rel=REL, mod=MOD):
    return check_test_source(src, mod, rel)


def test_good_file_passes():
    res = check(GOOD)
    assert res.ok, res.reasons
    assert res.test_names == ["test_cost"]


def test_path_rules():
    assert target_test_path(MOD) == REL
    for bad in (
        "tests/auto/conftest.py",
        "tests/auto/__init__.py",
        "tests/test_x.py",
        "tests/auto/sub/test_x.py",
        "tests/auto/test_X.py",
        "tests/auto/test_x.pth",
    ):
        assert not check(GOOD, rel=bad).ok, bad


@pytest.mark.parametrize(
    "snippet",
    [
        "import os\n",
        "import subprocess\n",
        "from importlib import import_module\n",
        "import sys\n",
        "from . import x\n",
        "from openjarvis.agents.hybrid._prices import *\n",
        "print('hi')\n",
        "X = cost('a', 1, 1)\n",
        "class TestA:\n    def test_a(self):\n        pass\n",
        "def helper():\n    return 1\n",
        "def pytest_configure(config):\n    pass\n",
        "pytestmark = 1\n",
        "pytest_plugins = ['x']\n",
        "@some.decorator\ndef test_d():\n    pass\n",
        "@pytest.mark.parametrize('a', make())\ndef test_p(a):\n    pass\n",
        "def test_e():\n    eval('1')\n",
        "def test_e():\n    exec('1')\n",
        "def test_e():\n    __import__('os')\n",
        "def test_e():\n    open('/etc/passwd')\n",
        "def test_e():\n    getattr(cost, 'x')\n",
        "def test_e():\n    cost.__globals__\n",
        "def test_e():\n    ().__class__.__bases__[0].__subclasses__()\n",
        "def test_e():\n    import os\n",
        "def test_e(monkeypatch):\n    monkeypatch.syspath_prepend('/x')\n",
        "def test_e(tmp_path):\n    (tmp_path / 'a').unlink()\n",
        "def test_e():\n    global X\n",
        "def test_e(a=cost('x', 1, 1)):\n    pass\n",
        "if True:\n    pass\n",
        "try:\n    pass\nexcept Exception:\n    pass\n",
        "def test_e():\n    s = 'a‮b'\n",
    ],
)
def test_forbidden(snippet):
    res = check(GOOD + "\n" + snippet)
    assert not res.ok, snippet


def test_must_import_target_and_have_tests():
    assert not check("import pytest\n\ndef test_a():\n    assert 1\n").ok
    assert not check("from openjarvis.agents.hybrid._prices import cost\n").ok


def test_size_and_syntax_limits():
    assert not check(GOOD + "\n" * 300).ok
    assert not check("def (:\n").ok
    assert not check("").ok


def test_duplicate_names_refused():
    dup = GOOD + "\n\ndef test_cost():\n    pass\n"
    assert not check(dup).ok
