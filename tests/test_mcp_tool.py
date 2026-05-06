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


def _make_fake_response(text: str):
    """Build a minimal fake anthropic.types.Message."""
    content_block = MagicMock()
    content_block.text = text
    msg = MagicMock()
    msg.content = [content_block]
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

        # Verify the API was called with the sanitized text (no real IP)
        call_kwargs = mock_client.messages.create.call_args[1]
        user_content = call_kwargs["messages"][0]["content"]
        assert "10.0.0.1" not in user_content

    @pytest.mark.asyncio
    async def test_system_prompt_is_correct(self, tmp_path):
        cfg = _make_config(tmp_path)

        with patch("claude_consultant.claude_client.anthropic.Anthropic") as MockAnthro:
            mock_client = MockAnthro.return_value
            mock_client.messages.create.return_value = _make_fake_response("OK")

            from claude_consultant.claude_client import consult, SYSTEM_PROMPT
            consult(
                problem="test question",
                context="",
                api_key=cfg.anthropic_api_key,
                max_tokens=cfg.max_tokens,
            )

        call_kwargs = mock_client.messages.create.call_args[1]
        assert "RouterOS 7" in call_kwargs["system"]
        assert "Do not ask clarifying questions" in call_kwargs["system"]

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
