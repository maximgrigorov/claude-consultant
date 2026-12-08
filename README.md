# Claude Consultant

An MCP server for on-demand technical second opinions. Hermes sends a focused question
and relevant excerpts to a locally installed Claude Code CLI. The CLI sends the sanitized
prompt to Claude, and Hermes receives the answer as a tool result. Codex CLI is optional.
The original Anthropic API backend remains available.

## Let Hermes configure itself

Give Hermes the [self-setup instructions](docs/hermes-setup.md). They cover installing the
stdio server and the [consult-on-doubt skill](skills/consult-on-doubt/SKILL.md) in the active
Hermes profile, verifying discovery, and making one short end-to-end call. The setup works
with any Hermes model that supports tool calls.

## Manual Hermes setup with Claude Team

On the machine that runs Hermes, as the same OS user:

```bash
cd "$HOME/claude-consultant"
python3.12 -m venv venv
venv/bin/python -m pip install -e .
claude auth login
claude auth status
```

Select your Claude Team workspace during login. The server expects `authMethod: claude.ai`.
With this login, [Anthropic documents](https://support.claude.com/en/articles/15036540)
that print-mode calls count against plan usage. Workspace overage settings still apply.

From the checkout, register the server in the active Hermes profile. Ensure the Hermes
process can find `claude` on its PATH. The project requires Python 3.11 or later and
installs the MCP 1.x SDK used by its server decorators.

```bash
hermes mcp add consultant --command "$PWD/venv/bin/claude-consultant" \
  --env CONSULTANT_BACKEND=claude-cli CONSULTANT_ENABLE_CODEX=0 "LOG_DIR=$PWD/logs"
hermes config set mcp_servers.consultant.timeout 120
```

Start a new Hermes session and ask it to use `consult_claude` for one short test question.
For routine use, add this instruction to the agent's prompt:

> Work through the task yourself. If a specific uncertainty could change your decision,
> call `consult_claude` once. Send the question, your hypothesis, and only the relevant
> logs or code. Evaluate the advice and use it in your answer. Consult again only when
> new evidence emerges.

To expose `consult_codex`, log in via `codex login` with ChatGPT and set
`CONSULTANT_ENABLE_CODEX=1` in the server environment using the Hermes CLI. Check with `codex login status`.
Each tool calls one provider. Errors and timeouts return to Hermes without a provider fallback.
The CLI processes start in an empty temporary directory and take the question on stdin.
Use recent CLI versions supporting the flags in `providers.py`.

## Existing systemd installation (SSE)

```bash
cd /home/mgrigorov/claude-consultant
cp .env.example .env
# Configure .env and make the chosen backend available to the systemd service user
sudo bash install.sh
```

SSE binds to loopback when a CLI backend is available. For local Hermes, use stdio above.

---

## Manual setup (without systemd)

```bash
python3.12 -m venv venv
source venv/bin/activate
pip install -e .
pip install pytest pytest-asyncio httpx   # for tests only

cp .env.example .env
# edit .env

# Run tests
pytest -v

# stdio MCP mode (for MCP clients like Claude Code)
set -a; source .env; set +a
claude-consultant

# HTTP mode (for testing with curl)
set -a; source .env; set +a
claude-consultant --http
```

---

## Project structure

```
claude-consultant/
├── src/claude_consultant/
│   ├── config.py          # Env-var configuration
│   ├── sanitizer.py       # Sanitization pipeline (zero external deps)
│   ├── claude_client.py   # Anthropic SDK wrapper
│   └── server.py          # Entrypoint: MCP stdio + HTTP modes
├── tests/
│   ├── test_sanitizer.py  # Pattern tests + edge cases
│   ├── test_mcp_tool.py   # MCP tool tests (mocked API)
│   └── test_http_endpoint.py  # HTTP auth + request tests
├── logs/                  # Created at runtime
├── .env.example
├── claude-consultant.service
├── install.sh
└── pyproject.toml
```

---

## Configuration

| Variable | Required | Default | Description |
|---|---|---|---|
| `CONSULTANT_BACKEND` | No | See below | `claude-cli` or `api` |
| `CONSULTANT_ENABLE_CODEX` | No | `0` | Set to `1` to expose the Codex MCP tool |
| `CONSULTANT_CLI_TIMEOUT` | No | `90` | Seconds per CLI consultation, including auth check |
| `ANTHROPIC_API_KEY` | API mode | — | Anthropic API key |
| `CONSULTANT_API_TOKEN` | HTTP mode | — | Bearer token for HTTP endpoint |
| `LOG_DIR` | No | `./logs` | Directory for log files |
| `MAX_TOKENS` | No | `2048` | API backend output token limit |
| `LOG_LEVEL` | No | `INFO` | Logging level |

---

An existing installation with an API key and no backend setting keeps using the API.
A keyless installation defaults to Claude CLI. Set the backend explicitly in Hermes.

## MCP tool: `consult_claude`

**Input**

| Field | Type | Description |
|---|---|---|
| `problem` | `string` (required) | Description of the problem |
| `context` | `string` (optional) | Config snippets, error output, logs |

**Output** — Claude's response as plain text.

**Example (Claude Code)**

```
Use the consult_claude tool with problem="BGP session drops every 30 minutes" and context="<router logs here>"
```

---

## HTTP API

### `POST /consult`

Requires `Authorization: Bearer <CONSULTANT_API_TOKEN>` header.

```bash
curl -s -X POST http://localhost:8765/consult \
     -H "Authorization: Bearer $CONSULTANT_API_TOKEN" \
     -H "Content-Type: application/json" \
     -d '{"problem": "OSPF neighbour not forming", "context": "interface ether1 is up"}'
```

**Response**
```json
{
  "answer": "Check that ...",
  "sanitized_fields": 0
}
```

### `GET /health`

No auth required. Returns `{"status": "ok"}`.

---

## Sanitization pipeline

The following patterns are detected and replaced **before** any data leaves the host:

| Pattern | Token |
|---|---|
| IPv4 addresses | `<IPv4_ADDR_N>` |
| IPv6 addresses | `<IPv6_ADDR_N>` |
| MAC addresses | `<MAC_ADDR_N>` |
| WireGuard keys (44-char base64) | `<WG_KEY_N>` |
| SSH/PEM private key blocks | `<SSH_PRIVATE_KEY_N>` |
| Generic private keys (base64 40+) | `<PRIVATE_KEY_N>` |
| Passwords (`password=X`, `passwd: X`, …) | `<PASSWORD_N>` |
| Bearer / API tokens | `<API_TOKEN_N>` |
| `/etc/ssl/`, `/etc/wireguard/`, … paths | `<SECRET_PATH_N>` |
| FQDNs (3+ labels with alpha TLD) | `<HOSTNAME_N>` |

**Preserved:** VLAN IDs, port numbers, protocol names, CIDR masks (`/24`),
RFC 1918 example ranges (`192.168.x.x/24`), RouterOS commands, error messages.

Every substitution is logged to `logs/sanitization.log` with pattern type and
character position. The reverse mapping is returned to the calling client.

---

## Running tests

```bash
source venv/bin/activate
pytest -v
```

---

## systemd management

```bash
sudo systemctl status claude-consultant
sudo systemctl restart claude-consultant
sudo journalctl -u claude-consultant -f
```

---

## Security notes

- Secrets are loaded exclusively from environment variables / `.env` file.
- The `.env` file is read by systemd's `EnvironmentFile=` directive; never committed to git.
- HTTP mode enforces Bearer token authentication on every request.
- systemd unit runs with `NoNewPrivileges=yes`, `PrivateTmp=yes`, `ProtectSystem=strict`.
- Protect the log directory. Exchange logs contain sanitized prompts and answers, and
  sanitization logs can include fragments of original values.
