# Set up the consultant in Hermes

Configure the `consultant` MCP server and install the `consult-on-doubt` skill in the active Hermes profile. Run the setup on the host where Hermes starts stdio servers, using the same OS account. Keep the current primary model and other tools as configured. Reuse the existing installation when updating.

## 1. Prepare the local tools

Look for an existing checkout of `maximgrigorov/claude-consultant`. If it is clean and on `main`, update it with `git pull --ff-only`. If it has local changes or is on another branch, use a separate clean checkout. For a new installation, run:

```bash
git clone https://github.com/maximgrigorov/claude-consultant.git "$HOME/claude-consultant"
cd "$HOME/claude-consultant"
```

Use an installed Python 3.11 or later. The example uses Python 3.12 explicitly because
`python3` can still point to Python 3.9 on macOS. Check an existing venv with
`venv/bin/python --version`; if it is too old, move it aside before creating its replacement.
From the chosen checkout, run:

```bash
python3.12 --version
python3.12 -m venv venv
venv/bin/python -m pip install -e .
command -v claude
```

If Claude Code is missing, follow Anthropic's installation guide for the current platform. Run `claude auth status` and check for `loggedIn: true` and `authMethod: claude.ai`. If sign-in is required, finish the remaining configuration and ask the owner to run `claude auth login` as the same OS user and select the Team workspace. Keep authentication tokens out of chat. [Claude Code setup](https://code.claude.com/docs/en/setup)

## 2. Register the stdio server

Use the Hermes CLI in the active profile. Check `hermes mcp list` first. For a new
registration, run these commands from the checkout:

```bash
hermes mcp add consultant --command "$PWD/venv/bin/claude-consultant" \
  --env CONSULTANT_BACKEND=claude-cli CONSULTANT_ENABLE_CODEX=0 "LOG_DIR=$PWD/logs"
hermes config set mcp_servers.consultant.timeout 120
```

For an existing registration, verify it with `hermes mcp test consultant`. Use
`hermes config set` for individual settings that need updating. Preserve any explicit
Codex opt-in. If Hermes runs as a service or in a container, check that its process
can access the absolute paths and find `claude` on PATH.

Hermes launches this installation over stdio. Skip the project's systemd unit. Keep Codex disabled on a new installation and preserve the owner's choice if they have already enabled it. When the owner requests Codex, verify the ChatGPT login with `codex login status` and set `CONSULTANT_ENABLE_CODEX: "1"`.

## 3. Install the skill and verify the connection

Install the skill in the same Hermes profile:

```bash
hermes skills install maximgrigorov/claude-consultant/skills/consult-on-doubt
```

If this Hermes version cannot install from a GitHub path, copy `skills/consult-on-doubt` from the checkout into the active profile's `skills/` directory. On subsequent runs, compare the installed `SKILL.md` with the checkout and preserve any user edits when updating.

1. Run `hermes mcp test consultant`. Run `/reload mcp` in Hermes or start a new session. Verify that the skill appears in the skills catalog and that `mcp_consultant_consult_claude` appears in the tool list. With the default settings, the Codex tool should be absent.
2. Once signed in, call the Claude tool once with `problem="Reply with one word: ready"` and empty context. This checks the end-to-end connection and uses a small amount of the Team allowance. If the call fails, report the error and keep the configured backend.
3. Report the profile and installation directory to the owner. Give separate results for tool discovery and the live call. If an interactive login or session restart is still required, say exactly what remains.

[Hermes MCP documentation](https://hermesagent.com/docs/user-guide/features/mcp) · [Hermes skills documentation](https://hermesagent.com/docs/user-guide/features/skills)
