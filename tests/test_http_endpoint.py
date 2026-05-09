"""Tests for the HTTP /consult endpoint."""

from __future__ import annotations

from unittest.mock import MagicMock, patch
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from claude_consultant.config import Config
from claude_consultant.server import make_http_app


def _make_config(tmp_path: Path, api_token: str = "test-secret-token") -> Config:
    return Config(
        anthropic_api_key="sk-test",
        log_dir=tmp_path / "logs",
        max_tokens=256,
        log_level="DEBUG",
        model="",
        consultant_api_token=api_token,
    )


def _mock_create(answer: str = "Use ospf redistribute."):
    """Return a mock for anthropic.Anthropic(...).messages.create(...)."""
    content = MagicMock()
    content.type = "text"
    content.text = answer
    msg = MagicMock()
    msg.content = [content]
    return MagicMock(return_value=msg)


@pytest.fixture()
def client(tmp_path: Path):
    cfg = _make_config(tmp_path)
    app = make_http_app(cfg)
    return TestClient(app, raise_server_exceptions=True), cfg


# ------------------------------------------------------------------ #
# Auth                                                                #
# ------------------------------------------------------------------ #

class TestAuth:
    def test_missing_token_returns_401(self, client):
        c, _ = client
        resp = c.post("/consult", json={"problem": "test"})
        assert resp.status_code == 401

    def test_wrong_token_returns_401(self, client):
        c, _ = client
        resp = c.post(
            "/consult",
            json={"problem": "test"},
            headers={"Authorization": "Bearer wrong-token"},
        )
        assert resp.status_code == 401

    def test_valid_token_accepted(self, client):
        c, cfg = client
        with patch("claude_consultant.claude_client.anthropic.Anthropic") as M:
            M.return_value.messages.create = _mock_create()
            resp = c.post(
                "/consult",
                json={"problem": "BGP issue"},
                headers={"Authorization": f"Bearer {cfg.consultant_api_token}"},
            )
        assert resp.status_code == 200


# ------------------------------------------------------------------ #
# Valid requests                                                      #
# ------------------------------------------------------------------ #

class TestValidRequests:
    def _auth(self, cfg: Config) -> dict[str, str]:
        return {"Authorization": f"Bearer {cfg.consultant_api_token}"}

    def test_basic_request_returns_answer(self, client):
        c, cfg = client
        expected = "Add ospf area 0."
        with patch("claude_consultant.claude_client.anthropic.Anthropic") as M:
            M.return_value.messages.create = _mock_create(expected)
            resp = c.post(
                "/consult",
                json={"problem": "OSPF not forming neighbour"},
                headers=self._auth(cfg),
            )
        assert resp.status_code == 200
        assert resp.json()["answer"] == expected

    def test_sanitized_fields_count_returned(self, client):
        c, cfg = client
        with patch("claude_consultant.claude_client.anthropic.Anthropic") as M:
            M.return_value.messages.create = _mock_create()
            resp = c.post(
                "/consult",
                json={"problem": "host 10.0.0.1 down", "context": "mac aa:bb:cc:dd:ee:ff"},
                headers=self._auth(cfg),
            )
        assert resp.status_code == 200
        assert resp.json()["sanitized_fields"] >= 2  # IPv4 + MAC

    def test_context_optional(self, client):
        c, cfg = client
        with patch("claude_consultant.claude_client.anthropic.Anthropic") as M:
            M.return_value.messages.create = _mock_create()
            resp = c.post(
                "/consult",
                json={"problem": "BGP issue"},
                headers=self._auth(cfg),
            )
        assert resp.status_code == 200

    def test_health_endpoint_no_auth(self, client):
        c, _ = client
        resp = c.get("/health")
        assert resp.status_code == 200
        assert resp.json() == {"status": "ok"}

    def test_ip_sanitized_before_forwarding(self, client):
        c, cfg = client
        with patch("claude_consultant.claude_client.anthropic.Anthropic") as M:
            M.return_value.messages.create = _mock_create()
            resp = c.post(
                "/consult",
                json={"problem": "host 192.168.1.1 unreachable"},
                headers=self._auth(cfg),
            )
        assert resp.status_code == 200
        # Verify the actual API call did not receive the real IP
        call_kwargs = M.return_value.messages.create.call_args[1]
        user_content = call_kwargs["messages"][0]["content"]
        assert "192.168.1.1" not in user_content


# ------------------------------------------------------------------ #
# Missing / invalid fields                                            #
# ------------------------------------------------------------------ #

class TestMissingFields:
    def _auth(self, cfg: Config) -> dict[str, str]:
        return {"Authorization": f"Bearer {cfg.consultant_api_token}"}

    def test_missing_problem_field_returns_422(self, client):
        c, cfg = client
        resp = c.post(
            "/consult",
            json={"context": "some logs"},
            headers=self._auth(cfg),
        )
        assert resp.status_code == 422

    def test_empty_problem_returns_400(self, client):
        c, cfg = client
        resp = c.post(
            "/consult",
            json={"problem": "   "},
            headers=self._auth(cfg),
        )
        assert resp.status_code == 400

    def test_empty_body_returns_422(self, client):
        c, cfg = client
        resp = c.post(
            "/consult",
            content=b"",
            headers={**self._auth(cfg), "Content-Type": "application/json"},
        )
        assert resp.status_code == 422
