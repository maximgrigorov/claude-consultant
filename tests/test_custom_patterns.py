"""Tests for custom sanitization patterns loaded from config."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from claude_consultant.sanitizer import Sanitizer
from claude_consultant.config import Config, CustomPattern


class TestCustomPatterns:
    """Custom patterns injected at runtime via configuration."""

    def test_custom_pattern_replaces_match(self) -> None:
        san = Sanitizer(custom_patterns=[
            ("internal_host", r"\bhost\d+\.internal\.corp\b", "INTERNAL_HOST"),
        ])
        text, subs = san.sanitize("connect to host42.internal.corp on port 443")
        assert "host42.internal.corp" not in text
        assert any(s.pattern_type == "INTERNAL_HOST" for s in subs)
        assert "443" in text

    def test_multiple_custom_patterns(self) -> None:
        san = Sanitizer(custom_patterns=[
            ("project_id", r"proj-[a-f0-9]{8}", "PROJECT_ID"),
            ("internal_host", r"\bhost\d+\.internal\.corp\b", "INTERNAL_HOST"),
        ])
        text, subs = san.sanitize("deploy proj-a1b2c3d4 to host7.internal.corp")
        assert "proj-a1b2c3d4" not in text
        assert "host7.internal.corp" not in text
        assert len(subs) == 2

    def test_custom_pattern_coexists_with_builtins(self) -> None:
        san = Sanitizer(custom_patterns=[
            ("project_id", r"proj-[a-f0-9]{8}", "PROJECT_ID"),
        ])
        text, subs = san.sanitize("proj-deadbeef at 10.0.0.1 with password=secret")
        assert "proj-deadbeef" not in text
        assert "10.0.0.1" not in text
        assert "secret" not in text
        types = {s.pattern_type for s in subs}
        assert "PROJECT_ID" in types
        assert "IPv4_ADDR" in types
        assert "PASSWORD" in types

    def test_custom_pattern_takes_priority_over_builtin(self) -> None:
        """Custom patterns are prepended, so they match first on overlap."""
        san = Sanitizer(custom_patterns=[
            ("special_ip", r"10\.99\.\d+\.\d+", "SPECIAL_IP"),
        ])
        text, subs = san.sanitize("host is 10.99.0.1")
        assert any(s.pattern_type == "SPECIAL_IP" for s in subs)

    def test_no_custom_patterns_same_as_default(self) -> None:
        san_default = Sanitizer()
        san_empty = Sanitizer(custom_patterns=[])
        text_d, subs_d = san_default.sanitize("host 10.0.0.1")
        text_e, subs_e = san_empty.sanitize("host 10.0.0.1")
        assert text_d == text_e
        assert len(subs_d) == len(subs_e)

    def test_restore_works_with_custom_patterns(self) -> None:
        san = Sanitizer(custom_patterns=[
            ("project_id", r"proj-[a-f0-9]{8}", "PROJECT_ID"),
        ])
        original = "deploy proj-deadbeef to 10.0.0.1"
        sanitized, subs = san.sanitize(original)
        restored = san.restore(sanitized, subs)
        assert restored == original


class TestConfigCustomPatterns:
    """Config loading of custom_patterns from JSON file."""

    def test_load_from_json(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "config.json"
        cfg_file.write_text(json.dumps({
            "custom_patterns": [
                {"name": "myhost", "regex": r"myhost\d+", "token_prefix": "MYHOST"},
            ]
        }))
        patterns = Config._load_custom_patterns(str(cfg_file))
        assert len(patterns) == 1
        assert patterns[0].name == "myhost"
        assert patterns[0].token_prefix == "MYHOST"

    def test_load_missing_file_returns_empty(self, tmp_path: Path) -> None:
        patterns = Config._load_custom_patterns(str(tmp_path / "nope.json"))
        assert patterns == []

    def test_load_malformed_entry_skipped(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "config.json"
        cfg_file.write_text(json.dumps({
            "custom_patterns": [
                {"name": "good", "regex": r"abc", "token_prefix": "GOOD"},
                {"name": "bad_no_regex"},
            ]
        }))
        patterns = Config._load_custom_patterns(str(cfg_file))
        assert len(patterns) == 1
        assert patterns[0].name == "good"

    def test_load_empty_patterns_list(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "config.json"
        cfg_file.write_text(json.dumps({"custom_patterns": []}))
        patterns = Config._load_custom_patterns(str(cfg_file))
        assert patterns == []

    def test_from_env_with_config(self, tmp_path: Path, monkeypatch) -> None:
        cfg_file = tmp_path / "config.json"
        cfg_file.write_text(json.dumps({
            "custom_patterns": [
                {"name": "test", "regex": r"test\d+", "token_prefix": "TEST"},
            ]
        }))
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
        monkeypatch.setenv("CONSULTANT_CONFIG", str(cfg_file))
        monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))

        cfg = Config.from_env()
        assert len(cfg.custom_patterns) == 1
        assert cfg.custom_patterns[0].token_prefix == "TEST"

    def test_from_env_without_config(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
        monkeypatch.delenv("CONSULTANT_CONFIG", raising=False)
        monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))

        cfg = Config.from_env()
        assert cfg.custom_patterns == []
