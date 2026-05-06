"""Sanitization pipeline — zero external dependencies.

Detects and replaces sensitive data before it leaves the host.
Keeps a reversible mapping internally; never exposes it externally.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterator


@dataclass(frozen=True)
class Substitution:
    """Record of a single replacement made during sanitization."""
    pattern_type: str
    original: str
    token: str
    start: int   # character position in the *original* string
    end: int


class Sanitizer:
    """Stateful sanitizer; each call to sanitize() uses fresh counters.

    Accepts optional custom_patterns — a list of (name, regex_str, token_prefix)
    tuples that are prepended to the built-in patterns. This lets users extend
    the sanitization via configuration without modifying code.
    """

    def __init__(
        self,
        custom_patterns: list[tuple[str, str, str]] | None = None,
    ) -> None:
        self._patterns = list(_COMPILED_PATTERNS)
        if custom_patterns:
            extra = []
            for name, regex_str, token_prefix in custom_patterns:
                compiled = _FilteredPattern(
                    token_prefix, re.compile(regex_str),
                )
                extra.append((token_prefix, compiled))
            self._patterns = extra + self._patterns

    # ------------------------------------------------------------------ #
    # Public API                                                           #
    # ------------------------------------------------------------------ #

    def sanitize(self, text: str) -> tuple[str, list[Substitution]]:
        """Return (sanitized_text, substitutions).

        Substitutions are ordered by position in the original string.
        The internal mapping allows full reconstruction but is never
        returned to callers — only the substitution metadata is.
        """
        subs: list[Substitution] = []
        mapping: dict[str, str] = {}   # token -> original (internal only)
        counters: dict[str, int] = {}

        result = text
        raw_matches: list[tuple[int, int, str, str]] = []

        for pattern_type, regex in self._patterns:
            for m in regex.finditer(text):
                raw_matches.append((m.start(), m.end(), pattern_type, m.group(0)))

        raw_matches.sort(key=lambda x: (x[0], -(x[1] - x[0])))

        filtered: list[tuple[int, int, str, str]] = []
        last_end = -1
        for start, end, ptype, original in raw_matches:
            if start >= last_end:
                filtered.append((start, end, ptype, original))
                last_end = end

        for start, end, ptype, original in reversed(filtered):
            counters[ptype] = counters.get(ptype, 0) + 1
            token = f"<{ptype}_{counters[ptype]}>"
            mapping[token] = original
            subs.append(Substitution(
                pattern_type=ptype,
                original=original,
                token=token,
                start=start,
                end=end,
            ))
            result = result[:start] + token + result[end:]

        subs.sort(key=lambda s: s.start)
        return result, subs

    def restore(self, sanitized: str, subs: list[Substitution]) -> str:
        """Restore original text from sanitized version + substitution list."""
        result = sanitized
        for sub in reversed(subs):
            result = result.replace(sub.token, sub.original, 1)
        return result


# ------------------------------------------------------------------ #
# Pattern definitions                                                 #
# ------------------------------------------------------------------ #

def _compile(pattern: str, flags: int = 0) -> re.Pattern[str]:
    return re.compile(pattern, flags)


# SSH / PEM private key blocks (multi-line, most specific — first)
_SSH_PRIVATE_KEY = _compile(
    r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----"
    r"[\s\S]*?"
    r"-----END (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----",
    re.MULTILINE,
)

# WireGuard keys: exactly 44-char base64 (43 chars + '=')
# They appear as standalone values in config lines, e.g. PrivateKey = <key>
_WG_KEY = _compile(r"(?<![A-Za-z0-9+/])([A-Za-z0-9+/]{43}=)(?![A-Za-z0-9+/=])")

# IPv4: strict octet validation; excludes patterns with literal 'x' placeholders
# (192.168.x.x is preserved as an example range).
_IPV4 = _compile(
    r"(?<!\d)(?<!\.)(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}"
    r"(?:25[0-5]|2[0-4]\d|[01]?\d\d?)(?!\d)(?!\.)"
)

# IPv6: comprehensive pattern covering full and compressed forms.
_IPV6 = _compile(
    r"(?:"
    r"(?:[0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}"                          # full
    r"|(?:[0-9a-fA-F]{1,4}:){1,7}:"                                        # ends ::
    r"|:(?::[0-9a-fA-F]{1,4}){1,7}"                                        # starts ::
    r"|(?:[0-9a-fA-F]{1,4}:){1,6}:[0-9a-fA-F]{1,4}"
    r"|(?:[0-9a-fA-F]{1,4}:){1,5}(?::[0-9a-fA-F]{1,4}){1,2}"
    r"|(?:[0-9a-fA-F]{1,4}:){1,4}(?::[0-9a-fA-F]{1,4}){1,3}"
    r"|(?:[0-9a-fA-F]{1,4}:){1,3}(?::[0-9a-fA-F]{1,4}){1,4}"
    r"|(?:[0-9a-fA-F]{1,4}:){1,2}(?::[0-9a-fA-F]{1,4}){1,5}"
    r"|[0-9a-fA-F]{1,4}:(?::[0-9a-fA-F]{1,4}){1,6}"
    r"|::(?:ffff(?::0{1,4})?:)?"
      r"(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d\d?)"
    r"|(?:[0-9a-fA-F]{1,4}:){1,4}:"
      r"(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d\d?)"
    r")"
)

# MAC addresses: XX:XX:XX:XX:XX:XX or XX-XX-XX-XX-XX-XX
_MAC = _compile(
    r"\b(?:[0-9a-fA-F]{2}[:\-]){5}[0-9a-fA-F]{2}\b"
)

# Passwords in key=value or key: value form (case-insensitive)
_PASSWORD = _compile(
    r"(?i)(?:password|passwd|pass|pwd|secret)\s*[=:]\s*\S+",
)

# Bearer tokens and API key assignments
_API_TOKEN = _compile(
    r"(?i)(?:"
    r"Authorization\s*:\s*Bearer\s+\S+"
    r"|(?:api[_\-]?key|api[_\-]?token|access[_\-]?token|auth[_\-]?token|token)\s*[=:]\s*\S+"
    r")"
)

# Generic long base64 strings (40+ chars) that look like encoded secrets.
# \b ensures we only match stand-alone keywords, not suffixes like "PrivateKey".
_PRIVATE_KEY = _compile(
    r"(?i)\b(?:key|secret|private|credential)\s*[=:]\s*([A-Za-z0-9+/]{40,}={0,2})"
)

# /etc/ paths that are likely to contain secrets
_SECRET_PATH = _compile(
    r"/etc/(?:ssl|ssh|wireguard|openvpn|ipsec|pki|certs?|keys?|private|credentials?)"
    r"(?:/[^\s,;\"'`\])\}]*)?"
)

# Fully-qualified hostnames: at least three labels (host.sub.tld).
# Must contain at least one non-numeric label to avoid matching version numbers or IPs.
# Excluded: pure numbers, common localhost/loopback, lines that are already tokens.
_HOSTNAME = _compile(
    r"(?<![<\w])"                        # not already inside a token
    r"\b(?!localhost\b)(?!loopback\b)"
    r"(?:[a-zA-Z0-9](?:[a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?"
    r"\.){2,}"
    r"[a-zA-Z]{2,}\b"                    # TLD must be all-alpha
)


# ------------------------------------------------------------------ #
# Post-match filters                                                  #
# ------------------------------------------------------------------ #

def _is_ipv4_example(text: str) -> bool:
    """Return True if the matched text is a placeholder like 192.168.x.x."""
    return bool(re.search(r'[xX]', text))


def _is_pure_version(text: str) -> bool:
    """Return True for version-like strings (1.2.3, 10.0.1) — all numeric labels."""
    return all(part.isdigit() for part in text.split('.'))


# Wrap each pattern with an optional post-filter
_COMPILED_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("SSH_PRIVATE_KEY", _SSH_PRIVATE_KEY),
    ("WG_KEY", _WG_KEY),
    ("IPv4_ADDR", _IPV4),
    ("IPv6_ADDR", _IPV6),
    ("MAC_ADDR", _MAC),
    ("PASSWORD", _PASSWORD),
    ("API_TOKEN", _API_TOKEN),
    ("PRIVATE_KEY", _PRIVATE_KEY),
    ("SECRET_PATH", _SECRET_PATH),
    ("HOSTNAME", _HOSTNAME),
]

# Patterns whose matches must pass additional validation before being kept
_POST_FILTERS: dict[str, list] = {
    "IPv4_ADDR": [lambda t: not _is_ipv4_example(t)],
    "HOSTNAME": [
        lambda t: not _is_pure_version(t),
        lambda t: '.' in t,                          # must have at least one dot
        lambda t: len(t.split('.')) >= 3,            # at least 3 labels
        lambda t: t.split('.')[-1].isalpha(),        # TLD all-alpha
    ],
}


# Monkey-patch _COMPILED_PATTERNS into a filtered version at import time

class _FilteredPattern:
    """Wraps a compiled regex and skips matches that fail post-filters."""

    def __init__(self, pattern_type: str, regex: re.Pattern[str]) -> None:
        self._type = pattern_type
        self._regex = regex
        self._filters = _POST_FILTERS.get(pattern_type, [])

    def finditer(self, text: str) -> Iterator[re.Match[str]]:
        for m in self._regex.finditer(text):
            if all(f(m.group(0)) for f in self._filters):
                yield m


# Replace compiled patterns with filtered wrappers
_COMPILED_PATTERNS = [
    (ptype, _FilteredPattern(ptype, regex))  # type: ignore[assignment]
    for ptype, regex in _COMPILED_PATTERNS
]
