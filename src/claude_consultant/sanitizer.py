"""Sanitization pipeline — zero external dependencies.

Detects and replaces sensitive data before it leaves the host.
Keeps a reversible mapping so callers can restore original values.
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

    def sanitize_pair(self, problem: str, context: str) -> tuple[str, str, list[Substitution]]:
        """Allocate distinct placeholders across both fields of one request."""
        counters: dict[str, int] = {}
        question, question_subs = self.sanitize(problem, counters=counters)
        evidence, evidence_subs = self.sanitize(context, counters=counters)
        return question, evidence, question_subs + evidence_subs

    def sanitize(
        self, text: str, *, counters: dict[str, int] | None = None,
    ) -> tuple[str, list[Substitution]]:
        """Return (sanitized_text, substitutions).

        Substitutions are ordered by position in the original string.
        """
        subs: list[Substitution] = []
        if counters is None:
            counters = {}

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
_WG_KEY = _compile(r"(?<![A-Za-z0-9+/])([A-Za-z0-9+/]{43}=)(?![A-Za-z0-9+/=])")

# Connection strings: protocol://user:password@host patterns, plus JDBC
_CONNECTION_STRING = _compile(
    r"(?i)(?:"
    r"(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp|oracle|mssql|ldaps?|https?)"
    r"://[^\s\"'`<>]+"
    r"|jdbc:[a-z:]+@[^\s\"'`<>]+"
    r")"
)

# JWT tokens: three base64url segments separated by dots
_JWT = _compile(
    r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}=*"
)

# Email addresses (user@domain)
_EMAIL = _compile(
    r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b"
)

# Home directory paths: /home/username/... — captures the username portion
_HOME_PATH = _compile(
    r"/home/[a-zA-Z0-9_][a-zA-Z0-9_.-]*(?:/[^\s,;\"'`\])\}]*)?"
)

# IPv4: strict octet validation; excludes patterns with literal 'x' placeholders
_IPV4 = _compile(
    r"(?<!\d)(?<!\.)(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}"
    r"(?:25[0-5]|2[0-4]\d|[01]?\d\d?)(?!\d)(?!\.)"
)

# IPv6: comprehensive pattern covering full and compressed forms.
_IPV6 = _compile(
    r"(?:"
    r"(?:[0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}"
    r"|(?:[0-9a-fA-F]{1,4}:){1,7}:"
    r"|:(?::[0-9a-fA-F]{1,4}){1,7}"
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
    r"(?i)(?:password|passwd|pass|pwd|secret|psk|passphrase)\s*[=:]\s*\S+",
)

# Bearer tokens and API key assignments
_API_TOKEN = _compile(
    r"(?i)(?:"
    r"Authorization\s*:\s*Bearer\s+\S+"
    r"|(?:api[_\-]?key|api[_\-]?token|access[_\-]?token|auth[_\-]?token|token"
    r"|client[_\-]?secret|client[_\-]?id)\s*[=:]\s*\S+"
    r")"
)

# Generic long base64 strings (40+ chars) that look like encoded secrets
_PRIVATE_KEY = _compile(
    r"(?i)\b(?:key|secret|private|credential)\s*[=:]\s*([A-Za-z0-9+/]{40,}={0,2})"
)

# Long hex strings (32+ chars) that look like hashes, tokens, or secrets
_HEX_SECRET = _compile(
    r"(?<![a-fA-F0-9])[a-fA-F0-9]{32,}(?![a-fA-F0-9])"
)

# /etc/ paths that are likely to contain secrets
_SECRET_PATH = _compile(
    r"/etc/(?:ssl|ssh|wireguard|openvpn|ipsec|pki|certs?|keys?|private|credentials?)"
    r"(?:/[^\s,;\"'`\])\}]*)?"
)

# Fully-qualified hostnames: at least three labels (host.sub.tld).
_HOSTNAME = _compile(
    r"(?<![<\w])"
    r"\b(?!localhost\b)(?!loopback\b)"
    r"(?:[a-zA-Z0-9](?:[a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?"
    r"\.){2,}"
    r"[a-zA-Z]{2,}\b"
)


# ------------------------------------------------------------------ #
# Post-match filters                                                  #
# ------------------------------------------------------------------ #

_FILE_EXTENSIONS = frozenset({
    "yaml", "yml", "json", "toml", "conf", "cfg", "ini", "xml",
    "example", "sample", "template", "bak", "orig", "old", "new",
    "md", "txt", "rst", "log", "csv",
    "py", "go", "rs", "js", "ts", "rb", "java", "c", "h", "cpp", "sh",
    "html", "css", "scss",
    "sql", "lock", "sum",
    "service", "timer", "socket", "target", "mount",
    "pem", "crt", "key", "csr", "cer",
})


def _is_ipv4_example(text: str) -> bool:
    """Return True if the matched text is a placeholder like 192.168.x.x."""
    return bool(re.search(r'[xX]', text))


def _is_pure_version(text: str) -> bool:
    """Return True for version-like strings (1.2.3, 10.0.1) — all numeric labels."""
    return all(part.isdigit() for part in text.split('.'))


def _is_file_extension(text: str) -> bool:
    """Return True if the match ends with a common file extension."""
    last_label = text.rsplit(".", 1)[-1].lower()
    return last_label in _FILE_EXTENSIONS


def _is_hex_hash_context(text: str) -> bool:
    """Return True for hex strings that are plausibly secrets (not color codes etc)."""
    if len(text) < 32:
        return False
    # Reject if it's all zeros or all f's — likely a mask or placeholder
    if text == "0" * len(text) or text.lower() == "f" * len(text):
        return False
    return True


# Patterns whose matches must pass additional validation before being kept
_POST_FILTERS: dict[str, list] = {
    "IPv4_ADDR": [lambda t: not _is_ipv4_example(t)],
    "HOSTNAME": [
        lambda t: not _is_pure_version(t),
        lambda t: '.' in t,
        lambda t: len(t.split('.')) >= 3,
        lambda t: t.split('.')[-1].isalpha(),
        lambda t: not _is_file_extension(t),
    ],
    "HEX_SECRET": [_is_hex_hash_context],
}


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


# Order matters: more specific patterns first to win on overlaps.
_COMPILED_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("SSH_PRIVATE_KEY", _SSH_PRIVATE_KEY),
    ("WG_KEY", _WG_KEY),
    ("CONNECTION_STRING", _CONNECTION_STRING),
    ("JWT", _JWT),
    ("EMAIL", _EMAIL),
    ("HOME_PATH", _HOME_PATH),
    ("IPv4_ADDR", _IPV4),
    ("IPv6_ADDR", _IPV6),
    ("MAC_ADDR", _MAC),
    ("PASSWORD", _PASSWORD),
    ("API_TOKEN", _API_TOKEN),
    ("PRIVATE_KEY", _PRIVATE_KEY),
    ("HEX_SECRET", _HEX_SECRET),
    ("SECRET_PATH", _SECRET_PATH),
    ("HOSTNAME", _HOSTNAME),
]

# Replace compiled patterns with filtered wrappers
_COMPILED_PATTERNS = [
    (ptype, _FilteredPattern(ptype, regex))  # type: ignore[assignment]
    for ptype, regex in _COMPILED_PATTERNS
]
