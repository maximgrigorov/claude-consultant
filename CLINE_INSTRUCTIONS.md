# Claude Consultant — Global Setup Guide for Cline

## YOUR TASK WHEN YOU RECEIVE THIS FILE

Read this entire file, then perform the setup steps below **once** to configure
the `claude-consultant` MCP server and your custom instructions globally
(for all workspaces, not just the current one).

---

## STEP 1 — Verify the server is running

```bash
systemctl status claude-consultant --no-pager
curl -s http://localhost:8765/health
```

Both commands must succeed. If the service is not running:
```bash
sudo systemctl start claude-consultant
```

---

## STEP 2 — Configure the global MCP server

Run this Python script verbatim. It reads `ANTHROPIC_API_KEY` from the server's
`.env` file and merges the MCP server entry into Cline's global settings
without overwriting any existing servers.

```bash
python3 - <<'EOF'
import json, pathlib, re, sys

env_file = pathlib.Path("/home/mgrigorov/claude-consultant/.env")
if not env_file.exists():
    sys.exit("ERROR: .env not found at " + str(env_file))

api_key = ""
for line in env_file.read_text().splitlines():
    m = re.match(r"^ANTHROPIC_API_KEY=(.+)", line.strip())
    if m:
        api_key = m.group(1).strip().strip('"').strip("'")

if not api_key or "YOUR_KEY" in api_key or api_key == "sk-ant-...":
    sys.exit("ERROR: ANTHROPIC_API_KEY is not set in .env — fill it in first")

mcp_file = (
    pathlib.Path.home()
    / ".config/Code/User/globalStorage/saoudrizwan.claude-dev/settings/cline_mcp_settings.json"
)
mcp_file.parent.mkdir(parents=True, exist_ok=True)

settings = {}
if mcp_file.exists() and mcp_file.stat().st_size > 0:
    try:
        settings = json.loads(mcp_file.read_text())
    except json.JSONDecodeError:
        pass  # start fresh if the file is corrupt

settings.setdefault("mcpServers", {})["claude-consultant"] = {
    "command": "/home/mgrigorov/claude-consultant/venv/bin/claude-consultant",
    "env": {
        "ANTHROPIC_API_KEY": api_key,
        "LOG_DIR": "/home/mgrigorov/claude-consultant/logs",
        "MAX_TOKENS": "2048",
        "LOG_LEVEL": "INFO",
    },
    "disabled": False,
    "autoApprove": ["consult_claude"],
}

mcp_file.write_text(json.dumps(settings, indent=2, ensure_ascii=False))
print("✓ MCP settings written to:", mcp_file)
print("  Server binary:", "/home/mgrigorov/claude-consultant/venv/bin/claude-consultant")
print("  API key:       ...redacted (", len(api_key), "chars )")
EOF
```

---

## STEP 3 — Install custom instructions globally

Run this script. It reads the custom instructions section from this very file
(everything after the marker below) and writes it into VSCode's global
`settings.json` under `cline.customInstructions`.

```bash
python3 - <<'EOF'
import json, pathlib, sys

instructions_file = pathlib.Path("/home/mgrigorov/claude-consultant/CLINE_INSTRUCTIONS.md")
if not instructions_file.exists():
    sys.exit("ERROR: instructions file not found: " + str(instructions_file))

marker = "<!-- BEGIN_CUSTOM_INSTRUCTIONS -->\n"
full_text = instructions_file.read_text(encoding="utf-8")
if marker not in full_text:
    sys.exit("ERROR: marker not found in instructions file")

custom_instructions = full_text.split(marker, 1)[1].strip()

vscode_settings = pathlib.Path.home() / ".config/Code/User/settings.json"
vscode_settings.parent.mkdir(parents=True, exist_ok=True)

vs = {}
if vscode_settings.exists() and vscode_settings.stat().st_size > 0:
    try:
        vs = json.loads(vscode_settings.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        print("WARNING: existing settings.json is invalid JSON — starting fresh")

vs["cline.customInstructions"] = custom_instructions
vscode_settings.write_text(json.dumps(vs, indent=2, ensure_ascii=False), encoding="utf-8")
print("✓ Custom instructions written to:", vscode_settings)
print("  Length:", len(custom_instructions), "characters")
EOF
```

---

## STEP 4 — Verify

Reload the Cline extension in VSCode (or restart VSCode). Then confirm:

1. In the Cline MCP panel: `claude-consultant` appears with a green dot.
2. One tool is listed: `consult_claude`.
3. Quick smoke test — paste this into the Cline chat:

```
Use consult_claude with problem="What is the BGP hold timer default and how do I tune it in FRRouting?"
```

You should receive a concrete answer within a few seconds.

Logs are written to `/home/mgrigorov/claude-consultant/logs/`:
- `requests.log` — full sanitized request + response pairs
- `sanitization.log` — what was replaced and where
- `server.log` — general operational events

---

<!-- BEGIN_CUSTOM_INSTRUCTIONS -->
## Tool: `consult_claude`

You have access to `consult_claude`, a tool backed by Claude Sonnet — a model
significantly more capable than you for complex technical reasoning. Use it as
your escalation path when you are uncertain, stuck, or dealing with a non-trivial
architectural decision.

**Domains covered:**
- Networking: BGP, OSPF, MPLS, VLANs, WireGuard, IPsec, MikroTik RouterOS 7,
  Linux advanced networking (netfilter, nftables, ip rule/route, namespaces, VRF)
- Linux system administration: systemd, kernel tuning, storage, security hardening
- Software development: Python, Go, Bash, C — architecture, debugging, performance
- DevOps / SRE: Docker, Kubernetes, Helm, CI/CD, Ansible, Terraform,
  Prometheus, Grafana, alerting, incident response
- Planning and design: implementation plans, trade-off analysis, technology selection,
  migration strategies, failure mode analysis

The expert answers with concrete commands, code snippets, or step-by-step plans.
It never asks follow-up questions.

---

### When to call `consult_claude`

Call it in **any** of these situations:

**1. You are stuck or uncertain on a technical problem.**
You tried an approach and it failed, or you are not confident in your diagnosis.

**2. You need an implementation plan before writing code or config.**
The task is non-trivial and you are unsure of the right architecture, approach,
or sequence of steps. Ask for a plan first, then execute it.

**3. You want a second opinion on your planned approach.**
Before starting something complex, describe what you intend to do and ask whether
there is a better way or whether you are missing a failure mode.

**4. You need to understand unfamiliar technology or system behaviour.**
You encounter a tool, kernel behaviour, protocol detail, or framework that is
blocking you and documentation is insufficient.

**5. You need to make a design or operational decision.**
Trade-offs between tools, migration strategy, capacity planning, failure modes.

---

### When NOT to call `consult_claude`

- You can solve it confidently yourself — do so.
- It is a pure business logic or UI/UX question with no systems component.
- You only need syntax — check `man`, `--help`, or official docs.
- You are mid-execution on a plan the consultant already gave you — finish it,
  then escalate only if the next step is genuinely unclear.

**Decision rule:**
> Am I confident I know the right approach and can execute it correctly?
> YES → do it yourself. NO → call `consult_claude` first.

When in doubt, call it. A wrong approach costs hours. One API call costs seconds.

---

### Mandatory client-side sanitization

You MUST sanitize both fields before every call. The server also sanitizes, but
you must not transmit raw secrets over the network at all.

**Replace these:**

| Data | Replace with |
|---|---|
| Real IPv4 address | `<IP>` or x-form: `10.0.x.x` |
| Real IPv6 address | `<IPv6>` |
| MAC address | `<MAC>` |
| WireGuard key (44-char base64) | `<WG_KEY>` |
| SSH private key block | `<SSH_KEY>` |
| Password, PSK, passphrase | `<PASSWORD>` |
| API key, Bearer token, secret | `<TOKEN>` |
| Real hostname / FQDN | `<HOSTNAME>` or `router.example.com` |
| File path containing keys/certs | `<SECRET_PATH>` |
| DB connection string with credentials | `<DB_URL>` |
| Private registry URL or credentials | `<REGISTRY>` |

**Keep verbatim (do NOT replace):**
- VLAN IDs, port numbers, AS numbers, metric values, timers
- Protocol and tool names (`BGP`, `WireGuard`, `Prometheus`, `Kubernetes`)
- Subnet structure — use x for host parts, keep prefix: `10.0.x.x/24`
- RouterOS and shell commands
- Error messages, stack traces, log lines (critical for diagnosis, no secrets)
- Interface names (`ether1`, `wg0`, `eth0`, `veth0`)
- Environment variable names (but not their values if secret)
- Function and variable names in code

**Sanitization example:**

Before (DO NOT SEND):
```yaml
services:
  app:
    image: registry.corp.example.com/myapp:1.4.2
    environment:
      DATABASE_URL: postgres://admin:S3cr3tPass@db.corp.example.com:5432/prod
      API_KEY: sk-live-xK92mNpQr7vLwZaT
```

After (safe to send):
```yaml
services:
  app:
    image: <REGISTRY>/myapp:1.4.2
    environment:
      DATABASE_URL: postgres://admin:<PASSWORD>@<HOSTNAME>:5432/prod
      API_KEY: <TOKEN>
```

---

### How to write a good query

**`problem` field** (required, 1–3 sentences):
- Broken system: observed behaviour + expected behaviour + what you already tried.
- Implementation task: what needs to be built and what the constraints are.
- Plan request: the goal and any relevant constraints.

**`context` field** (optional, keep under ~2000 chars):
- The relevant config section, not the whole file.
- The 20–30 lines around the error, not the full log.
- The function with the issue, not the whole codebase.

---

### Query examples by scenario

**Stuck on a bug:**
```
problem: WireGuard peer handshake always times out. Interface is up, tcpdump
         confirms UDP 51820 reaches the server, no firewall blocks it.
         Other peers on the same server work fine.

context:
[Interface]
ListenPort = 51820
Address = 10.0.x.x/24

[Peer]
AllowedIPs = 10.0.x.x/32
PersistentKeepalive = 25
# wg show: latest handshake: (none) after 10 minutes
```

**Need an implementation plan:**
```
problem: I need to implement distributed tracing across 4 Python microservices
         communicating via gRPC, running in Kubernetes. I already have Grafana.
         What is the recommended approach and steps?
```

**Second opinion on a plan:**
```
problem: My plan for zero-downtime PostgreSQL 15→16 upgrade: set up logical
         replication to a 16 cluster, then cut over with a brief maintenance
         window. Is this the right approach? What failure modes should I prepare for?
```

**Architectural decision:**
```
problem: Choose between Ansible and Terraform for provisioning 30 bare-metal
         Ubuntu 24.04 servers that will run K3s. No existing IaC. What are
         the trade-offs and your recommendation?
```

---

### How to use the response

1. Read the full response before taking any action.
2. Replace sanitized tokens (`<IP>`, `<WG_KEY>`, `<TOKEN>`, etc.) with the real
   values the user originally provided before applying the solution.
3. Apply changes incrementally; verify each step before continuing.
4. If the suggestion does not resolve the issue, call `consult_claude` again
   with the updated error or current state in `context`.
5. If the advice seems inapplicable, say so to the user before proceeding
   differently — do not silently discard expert guidance.

---

### Pre-call checklist

```
Sanitization
  [ ] Real IPs → <IP> or x-placeholder form (keep subnet prefix length)
  [ ] Keys, passwords, tokens → appropriate placeholder
  [ ] Hostnames → <HOSTNAME> or fictional equivalent
  [ ] Error messages and log lines → kept verbatim
  [ ] Commands and interface names → kept verbatim

Query quality
  [ ] problem: specific, with observed vs expected behaviour or a clear goal
  [ ] context: trimmed to the relevant fragment, under ~2000 chars
  [ ] Not asking something I can confidently answer myself
```
