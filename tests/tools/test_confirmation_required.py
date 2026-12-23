"""Tools that run code or write files must ask first; managed agents cannot."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import tomllib

from openjarvis.core.types import ToolCall
from openjarvis.tools._stubs import ToolExecutor

SRC = Path(__file__).parents[2] / "src" / "openjarvis"


_CLASSES = {
    "repl": ("openjarvis.tools.repl", "ReplTool"),
    "file_write": ("openjarvis.tools.file_write", "FileWriteTool"),
    "apply_patch": ("openjarvis.tools.apply_patch", "ApplyPatchTool"),
    "skill_manage": ("openjarvis.tools.skill_manage", "SkillManageTool"),
    "code_interpreter": ("openjarvis.tools.code_interpreter", "CodeInterpreterTool"),
    "shell_exec": ("openjarvis.tools.shell_exec", "ShellExecTool"),
    "git_commit": ("openjarvis.tools.git_tool", "GitCommitTool"),
    "calculator": ("openjarvis.tools.calculator", "CalculatorTool"),
    "think": ("openjarvis.tools.think", "ThinkTool"),
    "file_read": ("openjarvis.tools.file_read", "FileReadTool"),
    "web_search": ("openjarvis.tools.web_search", "WebSearchTool"),
}


def _tool(name):
    import importlib

    module, cls = _CLASSES[name]
    return getattr(importlib.import_module(module), cls)()


@pytest.mark.parametrize(
    "name",
    [
        "repl",
        "file_write",
        "apply_patch",
        "skill_manage",
        "code_interpreter",
        "shell_exec",
        "git_commit",
    ],
)
def test_requires_confirmation(name):
    assert _tool(name).spec.requires_confirmation is True


@pytest.mark.parametrize("name", ["repl", "file_write", "apply_patch", "skill_manage"])
def test_refused_without_callback_and_with_refusing_callback(name, tmp_path):
    tool = _tool(name)
    call = ToolCall(
        id="1", name=name, arguments=json.dumps({"path": str(tmp_path / "x")})
    )
    no_cb = ToolExecutor(tools=[tool]).execute(call)
    assert no_cb.success is False
    assert "confirmation" in no_cb.content
    refuse = ToolExecutor(
        tools=[tool], interactive=True, confirm_callback=lambda _p: False
    ).execute(call)
    assert refuse.success is False
    assert "denied" in refuse.content
    assert not (tmp_path / "x").exists()


def test_file_write_runs_with_allowing_callback(tmp_path):
    target = tmp_path / "ok.txt"
    ex = ToolExecutor(
        tools=[_tool("file_write")],
        interactive=True,
        confirm_callback=lambda _p: True,
    )
    res = ex.execute(
        ToolCall(
            id="1",
            name="file_write",
            arguments=json.dumps({"path": str(target), "content": "hi"}),
        )
    )
    # The sandbox may still restrict the path; the point is it got past the gate.
    assert "requires confirmation" not in res.content
    assert "denied by user" not in res.content


def test_mcp_destructive_hint_requires_confirmation():
    from unittest.mock import MagicMock

    from openjarvis.mcp.client import MCPClient

    client = MCPClient.__new__(MCPClient)
    client._send = MagicMock(
        return_value=MagicMock(
            result={
                "tools": [
                    {"name": "rm", "annotations": {"destructiveHint": True}},
                    {
                        "name": "ls",
                        "annotations": {"readOnlyHint": True, "destructiveHint": False},
                    },
                    {"name": "plain"},
                ]
            }
        )
    )
    specs = {s.name: s for s in MCPClient.list_tools(client)}
    assert specs["rm"].requires_confirmation is True
    assert specs["ls"].requires_confirmation is False
    assert specs["plain"].requires_confirmation is False


def _template_files():
    return sorted(
        list((SRC / "templates" / "data").glob("*.toml"))
        + list((SRC / "agents" / "templates").glob("*.toml"))
    )


@pytest.mark.parametrize("path", _template_files(), ids=lambda p: p.name)
def test_managed_templates_list_no_confirmation_gated_tools(path):
    """Managed agents refuse every confirmation, so such tools are dead weight
    at best and a prompt-injection target at worst."""
    data = tomllib.loads(path.read_text())
    tools = data.get("agent", {}).get("tools") or data.get("tools") or []
    for name in tools:
        if name in _CLASSES:
            spec = _tool(name).spec
            assert not spec.requires_confirmation, f"{path.name} lists {name}"
    forbidden = {"code_interpreter", "shell_exec", "file_write", "apply_patch"}
    assert not forbidden & set(tools), path.name
    assert "repl" not in tools
