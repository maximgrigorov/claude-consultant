import os
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from claude_consultant.config import Config
from claude_consultant.providers import ask


@pytest.mark.parametrize("codex", [False, True])
async def test_stdio_consultation(tmp_path, codex):
    script = (
        f"#!{sys.executable}\n"
        + """
import json, os, sys
if sys.argv[1:] == ["auth", "status"]:
    print(json.dumps({"loggedIn": True, "authMethod": "claude.ai"}))
else:
    prompt = sys.stdin.read()
    assert "private-detail" not in sys.argv
    assert "private-detail" in prompt and "10.11.12." not in prompt
    assert "<IPv4_ADDR_1>" in prompt and "<IPv4_ADDR_2>" in prompt
    assert "ANTHROPIC_API_KEY" not in os.environ
    print("consultant reply")
"""
    )
    for name in ["claude", "codex"]:
        binary = tmp_path / name
        binary.write_text(script)
        binary.chmod(0o755)
    env = {
        "PATH": str(tmp_path) + os.pathsep + os.environ["PATH"],
        "CONSULTANT_BACKEND": "claude-cli",
        "ANTHROPIC_API_KEY": "ignored",
        "LOG_DIR": str(tmp_path),
        "CONSULTANT_ENABLE_CODEX": str(int(codex)),
    }
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "claude_consultant.server"], env=env
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()
        names = [tool.name for tool in (await session.list_tools()).tools]
        assert names == (["consult_claude", "consult_codex"] if codex else ["consult_claude"])
        for name in names:
            result = await session.call_tool(
                name, {"problem": "private-detail 10.11.12.10", "context": "10.11.12.13"}
            )
            assert not result.isError
            assert "consultant reply" in result.content[0].text
        if not codex:
            assert (await session.call_tool("consult_codex", {"problem": "test"})).isError


async def test_refuse_api_login(tmp_path, monkeypatch):
    binary = tmp_path / "claude"
    binary.write_text('#!/bin/sh\necho \'{"loggedIn":true,"authMethod":"api_key"}\'\n')
    binary.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    cfg = Config("", Path(tmp_path), 256, "INFO")
    with pytest.raises(RuntimeError, match="Sign in"):
        await ask(cfg, "claude-cli", "hi", "", "")


async def test_cli_deadline(tmp_path, monkeypatch):
    binary = tmp_path / "claude"
    binary.write_text(f"#!{sys.executable}\nimport time\ntime.sleep(30)\n")
    binary.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    cfg = Config("", tmp_path, 256, "INFO", cli_timeout=1)
    with pytest.raises(RuntimeError, match="timed out"):
        await ask(cfg, "claude-cli", "hi", "", "")
