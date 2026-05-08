"""Thin wrapper around the Anthropic SDK."""

from __future__ import annotations

import anthropic
from datetime import date

_SYSTEM_PROMPT_BASE = (
    "You are a senior engineer with deep expertise across networking "
    "(BGP, OSPF, MPLS, WireGuard, IPsec, MikroTik RouterOS 7), Linux system "
    "administration, software development (Python, Go, Bash, C), DevOps, SRE, "
    "and infrastructure (Docker, Kubernetes, Ansible, Terraform, CI/CD pipelines, "
    "observability). "
    "When asked about a problem: diagnose it and give a concrete fix with commands "
    "or code. "
    "When asked how to implement something or what plan to follow: outline a clear, "
    "opinionated step-by-step plan with the recommended approach and its trade-offs. "
    "Be concise. Do not ask clarifying questions."
)

MODEL = "claude-sonnet-4-6"


def _system_prompt() -> str:
    return f"Today's date is {date.today().isoformat()}. {_SYSTEM_PROMPT_BASE}"


def consult(
    problem: str,
    context: str,
    api_key: str,
    max_tokens: int = 2048,
) -> str:
    """Send a question to Claude and return the text response."""
    client = anthropic.Anthropic(api_key=api_key)

    user_content = problem
    if context.strip():
        user_content = f"{problem}\n\nContext:\n{context}"

    message = client.messages.create(
        model=MODEL,
        max_tokens=max_tokens,
        system=_system_prompt(),
        messages=[{"role": "user", "content": user_content}],
        tools=[{"type": "web_search_20250305", "name": "web_search", "max_uses": 3}],
    )

    return "\n\n".join(
        block.text for block in message.content if block.type == "text"  # type: ignore[union-attr]
    )
