"""Dispatch a sanitized, one-shot consultation to the selected provider."""

import asyncio
import json
import os
from tempfile import TemporaryDirectory

from . import claude_client
from .config import Config


async def _run(args: list[str], cwd: str, env: dict[str, str], prompt: str = "") -> str:
    try:
        process = await asyncio.create_subprocess_exec(
            *args,
            cwd=cwd,
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"{args[0]} is missing from the MCP server's PATH") from exc
    try:
        output, _ = await process.communicate(prompt.encode())
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode:
        raise RuntimeError(
            f"{args[0]} exited with status {process.returncode}. Check CLI version, "
            "login and usage limits as the OS user running this server."
        )
    return output.decode().strip()


async def ask(cfg: Config, backend: str, problem: str, context: str, model: str) -> str:
    if backend == "api":
        return await asyncio.to_thread(
            claude_client.consult,
            problem,
            context,
            cfg.anthropic_api_key,
            cfg.max_tokens,
            model or claude_client.DEFAULT_MODEL,
        )

    # Preserve local CLI login and proxy settings, never pass the server's API keys.
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        in {
            "HOME",
            "PATH",
            "LANG",
            "LC_ALL",
            "TMPDIR",
            "XDG_CONFIG_HOME",
            "XDG_RUNTIME_DIR",
            "DBUS_SESSION_BUS_ADDRESS",
            "HTTPS_PROXY",
            "HTTP_PROXY",
            "NO_PROXY",
            "https_proxy",
            "http_proxy",
            "no_proxy",
            "SSL_CERT_FILE",
            "NODE_EXTRA_CA_CERTS",
            "CLAUDE_CONFIG_DIR",
            "CODEX_HOME",
            "USER",
            "LOGNAME",
            "SystemRoot",
        }
    }
    instructions = "Give a concise technical second opinion using only the supplied text."
    question = f"{problem}\n\nContext:\n{context}" if context.strip() else problem
    with TemporaryDirectory(prefix="consult-") as cwd:
        try:
            async with asyncio.timeout(cfg.cli_timeout):
                if backend == "claude-cli":
                    auth = json.loads(await _run(["claude", "auth", "status"], cwd, env))
                    if auth.get("authMethod") != "claude.ai" or not auth.get("loggedIn"):
                        raise RuntimeError("Sign in to your Claude plan with 'claude auth login'.")
                    args = [
                        "claude",
                        "-p",
                        "--safe-mode",
                        "--tools",
                        "",
                        "--strict-mcp-config",
                        "--no-session-persistence",
                        "--max-turns",
                        "1",
                        "--output-format",
                        "text",
                        "--system-prompt",
                        instructions,
                    ]
                elif backend == "codex" and cfg.enable_codex:
                    args = [
                        "codex",
                        "exec",
                        "--ignore-user-config",
                        "--ephemeral",
                        "--skip-git-repo-check",
                        "--sandbox",
                        "read-only",
                        "-c",
                        'forced_login_method="chatgpt"',
                        "-c",
                        'web_search="disabled"',
                        "--disable",
                        "shell_tool",
                        "--disable",
                        "apps",
                    ]
                    question = f"{instructions}\n\n{question}"
                else:
                    raise ValueError(f"Unavailable consultant: {backend}")
                if model:
                    if model.startswith("-") or any(ch.isspace() for ch in model):
                        raise ValueError("Invalid model identifier")
                    args.extend(["--model", model])
                if backend == "codex":
                    args.append("-")
                answer = await _run(args, cwd, env, question)
        except TimeoutError as exc:
            raise RuntimeError(f"{backend} timed out after {cfg.cli_timeout}s") from exc
    if not answer:
        raise RuntimeError(f"{backend} returned an empty answer")
    return answer
