"""Tests for the MCP consult_claude tool (Claude API mocked)."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def _make_config(tmp_path):
    from claude_consultant.config import Config
    return Config(
        anthropic_api_key="test-key",
        log_dir=tmp_path / "logs",
        max_tokens=256,
        log_level="DEBUG",
        consultant_api_token="test-token",
    )


def _make_text_block(text: str) -> MagicMock:
    block = MagicMock()
    block.type = "text"
    block.text = text
    return block


def _make_tool_block(block_type: str) -> MagicMock:
    block = MagicMock()
    block.type = block_type
    return block


def _make_fake_response(text: str):
    """Build a minimal fake anthropic.types.Message (single text block)."""
    msg = MagicMock()
    msg.content = [_make_text_block(text)]
    return msg


def _make_web_search_response(text_parts: list[str]) -> MagicMock:
    """Fake response with server_tool_use + web_search_tool_result + multiple text blocks."""
    msg = MagicMock()
    msg.content = [
        _make_tool_block("server_tool_use"),
        _make_tool_block("web_search_tool_result"),
        *[_make_text_block(part) for part in text_parts],
    ]
    return msg


class TestConsultTool:
    """Integration-level tests: MCP handler + sanitizer, Claude API mocked."""

    @pytest.mark.asyncio
    async def test_clean_input_reaches_claude(self, tmp_path):
        cfg = _make_config(tmp_path)
        fake_answer = "Use /ip route add dst-address=0.0.0.0/0 gateway=<IPv4_ADDR_1>"

        with patch("claude_consultant.claude_client.anthropic.Anthropic") as MockAnthro:
            mock_client = MockAnthro.return_value
            mock_client.messages.create.return_value = _make_fake_response(fake_answer)

            from claude_consultant.claude_client import consult
            result = consult(
                problem="BGP session not establishing",
                context="",
                api_key=cfg.anthropic_api_key,
                max_tokens=cfg.max_tokens,
            )

        assert result == fake_answer
        mock_client.messages.create.assert_called_once()
        call_kwargs = mock_client.messages.create.call_args[1]
        assert call_kwargs["model"] == "claude-sonnet-4-6"
        assert call_kwargs["max_tokens"] == 256

    @pytest.mark.asyncio
    async def test_ip_in_problem_sanitized_before_api_call(self, tmp_path):
        cfg = _make_config(tmp_path)

        with patch("claude_consultant.claude_client.anthropic.Anthropic") as MockAnthro:
            mock_client = MockAnthro.return_value
            mock_client.messages.create.return_value = _make_fake_response("Use static route.")

            from claude_consultant.sanitizer import Sanitizer
            from claude_consultant.claude_client import consult

            san = Sanitizer()
            problem = "why is 10.0.0.1 unreachable?"
            clean_problem, subs = san.sanitize(problem)

            assert "10.0.0.1" not in clean_problem
            assert any(s.pattern_type == "IPv4_ADDR" for s in subs)

            result = consult(
                problem=clean_problem,
                context="",
                api_key=cfg.anthropic_api_key,
                max_tokens=cfg.max_tokens,
            )

        call_kwargs = mock_client.messages.create.call_args[1]
        user_content = call_kwargs["messages"][0]["content"]
        assert "10.0.0.1" not in user_content

    @pytest.mark.asyncio
    async def test_system_prompt_contains_key_domains(self, tmp_path):
        cfg = _make_config(tmp_path)

        with patch("claude_consultant.claude_client.anthropic.Anthropic") as MockAnthro:
            mock_client = MockAnthro.return_value
            mock_client.messages.create.return_value = _make_fake_response("OK")

            from claude_consultant.claude_client import consult
            from datetime import date
            consult(
                problem="test question",
                context="",
                api_key=cfg.anthropic_api_key,
                max_tokens=cfg.max_tokens,
            )

        call_kwargs = mock_client.messages.create.call_args[1]
        prompt = call_kwargs["system"]
        assert date.today().isoformat() in prompt
        assert "RouterOS 7" in prompt
        assert "RHEL" in prompt
        assert "Ubuntu" in prompt
        assert "WinRM" in prompt
        assert "TeamCity" in prompt
        assert "OKD" in prompt
        assert "web search" in prompt.lower()
        assert "Do not ask clarifying questions" in prompt

    @pytest.mark.asyncio
    async def test_model_override(self, tmp_path):
        cfg = _make_config(tmp_path)

        with patch("claude_consultant.claude_client.anthropic.Anthropic") as MockAnthro:
            mock_client = MockAnthro.return_value
            mock_client.messages.create.return_value = _make_fake_response("OK")

            from claude_consultant.claude_client import consult
            consult(
                problem="test",
                context="",
                api_key=cfg.anthropic_api_key,
                max_tokens=cfg.max_tokens,
                model="claude-haiku-4-5",
            )

        call_kwargs = mock_client.messages.create.call_args[1]
        assert call_kwargs["model"] == "claude-haiku-4-5"

    @pytest.mark.asyncio
    async def test_default_model_used_when_not_overridden(self, tmp_path):
        cfg = _make_config(tmp_path)

        with patch("claude_consultant.claude_client.anthropic.Anthropic") as MockAnthro:
            mock_client = MockAnthro.return_value
            mock_client.messages.create.return_value = _make_fake_response("OK")

            from claude_consultant.claude_client import consult
            consult(
                problem="test",
                context="",
                api_key=cfg.anthropic_api_key,
                max_tokens=cfg.max_tokens,
            )

        call_kwargs = mock_client.messages.create.call_args[1]
        assert call_kwargs["model"] == "claude-sonnet-4-6"

    @pytest.mark.asyncio
    async def test_context_appended_to_problem(self, tmp_path):
        cfg = _make_config(tmp_path)

        with patch("claude_consultant.claude_client.anthropic.Anthropic") as MockAnthro:
            mock_client = MockAnthro.return_value
            mock_client.messages.create.return_value = _make_fake_response("OK")

            from claude_consultant.claude_client import consult
            consult(
                problem="BGP flapping",
                context="log shows: hold timer expired",
                api_key=cfg.anthropic_api_key,
                max_tokens=cfg.max_tokens,
            )

        call_kwargs = mock_client.messages.create.call_args[1]
        user_content = call_kwargs["messages"][0]["content"]
        assert "BGP flapping" in user_content
        assert "hold timer expired" in user_content

    @pytest.mark.asyncio
    async def test_password_in_context_sanitized(self, tmp_path):
        cfg = _make_config(tmp_path)

        with patch("claude_consultant.claude_client.anthropic.Anthropic") as MockAnthro:
            mock_client = MockAnthro.return_value
            mock_client.messages.create.return_value = _make_fake_response("Check auth.")

            from claude_consultant.sanitizer import Sanitizer
            from claude_consultant.claude_client import consult

            san = Sanitizer()
            context = "password=SuperSecret123"
            clean_context, subs = san.sanitize(context)

            assert "SuperSecret123" not in clean_context

            consult(
                problem="auth failing",
                context=clean_context,
                api_key=cfg.anthropic_api_key,
                max_tokens=cfg.max_tokens,
            )

        call_kwargs = mock_client.messages.create.call_args[1]
        user_content = call_kwargs["messages"][0]["content"]
        assert "SuperSecret123" not in user_content

    @pytest.mark.asyncio
    async def test_wg_key_in_context_sanitized(self, tmp_path):
        WG_KEY = "YFAnE0psgIdiAF7XR4abxiwVRnlMfgBmEAMuMl+YGTA="
        cfg = _make_config(tmp_path)

        with patch("claude_consultant.claude_client.anthropic.Anthropic") as MockAnthro:
            mock_client = MockAnthro.return_value
            mock_client.messages.create.return_value = _make_fake_response("Check WG config.")

            from claude_consultant.sanitizer import Sanitizer
            from claude_consultant.claude_client import consult

            san = Sanitizer()
            context = f"[Interface]\nPrivateKey = {WG_KEY}\nAddress = 10.0.0.2/24"
            clean_context, subs = san.sanitize(context)

            assert WG_KEY not in clean_context

            consult(
                problem="WireGuard not connecting",
                context=clean_context,
                api_key=cfg.anthropic_api_key,
                max_tokens=cfg.max_tokens,
            )

        call_kwargs = mock_client.messages.create.call_args[1]
        user_content = call_kwargs["messages"][0]["content"]
        assert WG_KEY not in user_content

    @pytest.mark.asyncio
    async def test_web_search_tool_passed_to_api(self, tmp_path):
        cfg = _make_config(tmp_path)

        with patch("claude_consultant.claude_client.anthropic.Anthropic") as MockAnthro:
            mock_client = MockAnthro.return_value
            mock_client.messages.create.return_value = _make_fake_response("Answer.")

            from claude_consultant.claude_client import consult
            consult(problem="test", context="", api_key=cfg.anthropic_api_key, max_tokens=cfg.max_tokens)

        call_kwargs = mock_client.messages.create.call_args[1]
        tools = call_kwargs["tools"]
        assert len(tools) == 1
        assert tools[0]["type"] == "web_search_20250305"
        assert tools[0]["name"] == "web_search"
        assert tools[0]["max_uses"] == 3

    @pytest.mark.asyncio
    async def test_web_search_response_text_extracted(self, tmp_path):
        """Non-text blocks (server_tool_use, web_search_tool_result) are filtered out."""
        cfg = _make_config(tmp_path)
        parts = ["Linux kernel 7.0.4 ", "was released on May 7, 2026."]

        with patch("claude_consultant.claude_client.anthropic.Anthropic") as MockAnthro:
            mock_client = MockAnthro.return_value
            mock_client.messages.create.return_value = _make_web_search_response(parts)

            from claude_consultant.claude_client import consult
            result = consult(problem="latest kernel?", context="", api_key=cfg.anthropic_api_key, max_tokens=cfg.max_tokens)

        assert "server_tool_use" not in result
        assert "web_search_tool_result" not in result
        assert "Linux kernel 7.0.4" in result
        assert "May 7, 2026" in result

    @pytest.mark.asyncio
    async def test_response_with_only_tool_blocks_returns_empty(self, tmp_path):
        """If API returns no text blocks, result is empty string (not an exception)."""
        cfg = _make_config(tmp_path)

        with patch("claude_consultant.claude_client.anthropic.Anthropic") as MockAnthro:
            mock_client = MockAnthro.return_value
            msg = MagicMock()
            msg.content = [_make_tool_block("server_tool_use")]
            mock_client.messages.create.return_value = msg

            from claude_consultant.claude_client import consult
            result = consult(problem="test", context="", api_key=cfg.anthropic_api_key, max_tokens=cfg.max_tokens)

        assert result == ""
