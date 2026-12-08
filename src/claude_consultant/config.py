"""Configuration loaded from environment variables and optional JSON file."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class CustomPattern:
    """A user-defined sanitization pattern."""
    name: str
    regex: str
    token_prefix: str  # e.g. "INTERNAL_HOST" → produces <INTERNAL_HOST_1>, <INTERNAL_HOST_2>, …


@dataclass
class Config:
    anthropic_api_key: str
    log_dir: Path
    max_tokens: int
    log_level: str
    model: str = ""
    consultant_api_token: str = ""
    custom_patterns: list[CustomPattern] = field(default_factory=list)

    backend: str = "api"
    enable_codex: bool = False
    cli_timeout: int = 90

    @classmethod
    def from_env(cls) -> "Config":
        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        backend = os.environ.get("CONSULTANT_BACKEND", "api" if api_key else "claude-cli")
        if backend not in {"claude-cli", "api"}:
            raise ValueError("CONSULTANT_BACKEND must be claude-cli or api")
        timeout = int(os.environ.get("CONSULTANT_CLI_TIMEOUT", "90"))
        if timeout <= 0:
            raise ValueError("CONSULTANT_CLI_TIMEOUT must be positive")
        if backend == "api" and not api_key:
            raise ValueError("ANTHROPIC_API_KEY environment variable is required")

        log_dir = Path(os.environ.get("LOG_DIR", "/home/mgrigorov/claude-consultant/logs"))

        max_tokens_raw = os.environ.get("MAX_TOKENS", "2048")
        try:
            max_tokens = int(max_tokens_raw)
        except ValueError:
            raise ValueError(f"MAX_TOKENS must be an integer, got: {max_tokens_raw!r}")

        log_level = os.environ.get("LOG_LEVEL", "INFO").upper()
        model = os.environ.get("CONSULTANT_MODEL", "")
        consultant_api_token = os.environ.get("CONSULTANT_API_TOKEN", "")

        config_path = os.environ.get("CONSULTANT_CONFIG", "")
        custom_patterns = cls._load_custom_patterns(config_path) if config_path else []

        return cls(
            anthropic_api_key=api_key,
            log_dir=log_dir,
            max_tokens=max_tokens,
            log_level=log_level,
            model=model,
            consultant_api_token=consultant_api_token,
            custom_patterns=custom_patterns,
            backend=backend,
            cli_timeout=timeout,
            enable_codex=os.environ.get("CONSULTANT_ENABLE_CODEX") == "1",
        )

    @staticmethod
    def _load_custom_patterns(path: str) -> list[CustomPattern]:
        """Load custom sanitization patterns from a JSON config file.

        Expected format:
        {
          "custom_patterns": [
            {"name": "internal_host", "regex": "myhost\\d+\\.internal", "token_prefix": "INTERNAL_HOST"},
            {"name": "project_id", "regex": "proj-[a-f0-9]{8}", "token_prefix": "PROJECT_ID"}
          ]
        }
        """
        p = Path(path)
        if not p.exists():
            return []

        data = json.loads(p.read_text(encoding="utf-8"))
        raw = data.get("custom_patterns", [])
        patterns = []
        for entry in raw:
            if not all(k in entry for k in ("name", "regex", "token_prefix")):
                continue
            patterns.append(CustomPattern(
                name=entry["name"],
                regex=entry["regex"],
                token_prefix=entry["token_prefix"],
            ))
        return patterns
