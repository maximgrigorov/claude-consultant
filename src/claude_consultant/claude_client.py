"""Thin wrapper around the Anthropic SDK."""

from __future__ import annotations

import anthropic

SYSTEM_PROMPT = (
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
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_content}],
    )

    return message.content[0].text  # type: ignore[union-attr]
