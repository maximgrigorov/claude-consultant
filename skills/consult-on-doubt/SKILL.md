---
name: consult-on-doubt
description: Request a second opinion through the consultant MCP server when a specific uncertainty could change a technical decision or the user explicitly asks for a consultation.
---

# Get a second opinion on a technical decision

1. State your tentative conclusion and check the available evidence locally. If a test, code inspection, or log entry can settle the question, perform that check yourself.
2. If two plausible explanations remain and they imply different actions, call `mcp_consultant_consult_claude` once. Use the tool name advertised in the current session. In `problem`, include the question, your hypothesis, and the decision that depends on the answer. In `context`, include only relevant evidence and the results of checks already performed. This excerpt goes to an external provider. Omit secrets and personal data.
3. For example, ask “After the update, one of two workers still reads the old configuration. I suspect a process-local cache. What test would distinguish that from a connection to a different replica?” The versions and two relevant log lines are enough.
4. Verify the suggested diagnostic step and use the result in your answer. If the advice conflicts with your observations, identify the assumption still in doubt. Consult again only when substantial new evidence emerges.
5. If the user specifically requests Codex, call `mcp_consultant_consult_codex` when available. Avoid sending the same question to both providers automatically. If the tool is unavailable, sign-in fails, a usage limit is reached, or the call times out, report what happened and continue with available local checks. Preserve the owner's provider settings.
