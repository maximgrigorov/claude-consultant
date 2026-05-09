"""Main entrypoint.

Usage:
    claude-consultant           # stdio MCP server (default)
    claude-consultant --http    # HTTP REST server on port 8765
    claude-consultant --sse     # MCP SSE server on port 8765 (for Zed/Cline)
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time
from datetime import datetime
from pathlib import Path


def _setup_logging(log_dir: Path, log_level: str) -> logging.Logger:
    log_dir.mkdir(parents=True, exist_ok=True)

    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")

    file_handler = logging.FileHandler(log_dir / "server.log")
    file_handler.setFormatter(fmt)

    sanitization_handler = logging.FileHandler(log_dir / "sanitization.log")
    sanitization_handler.setFormatter(fmt)
    sanitization_handler.addFilter(lambda r: r.name.endswith("sanitizer"))

    root = logging.getLogger()
    root.setLevel(getattr(logging, log_level, logging.INFO))
    root.addHandler(file_handler)

    san_logger = logging.getLogger("claude_consultant.sanitizer")
    san_logger.addHandler(sanitization_handler)

    return logging.getLogger("claude_consultant.server")


class _ExchangeLog:
    """Appends full sanitized request/response pairs to logs/requests.log."""

    _WIDE = "═" * 72
    _THIN = "─" * 40

    def __init__(self, log_dir: Path) -> None:
        log_dir.mkdir(parents=True, exist_ok=True)
        self._path = log_dir / "requests.log"

    def record(
        self,
        *,
        mode: str,
        problem: str,
        context: str,
        response: str | None,
        elapsed_s: float,
        n_subs: int,
        error: str | None = None,
    ) -> None:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        sub_note = (
            f"{n_subs} substitution{'s' if n_subs != 1 else ''}"
            if n_subs else "no substitutions"
        )
        status = "ERROR" if error else "OK"

        lines: list[str] = [
            "",
            self._WIDE,
            f"{now}  [{mode.upper()}]  {sub_note}  status={status}  elapsed={elapsed_s:.2f}s",
            self._WIDE,
            "",
            "PROBLEM",
            self._THIN,
            problem.strip(),
        ]

        if context.strip():
            lines += [
                "",
                "CONTEXT",
                self._THIN,
                context.strip(),
            ]

        if error:
            lines += [
                "",
                "ERROR",
                self._THIN,
                error,
            ]
        else:
            lines += [
                "",
                "RESPONSE",
                self._THIN,
                (response or "").strip(),
            ]

        lines.append("")

        entry = "\n".join(lines)
        with open(self._path, "a", encoding="utf-8") as fh:
            fh.write(entry + "\n")


def _format_substitution_header(subs: list) -> str:
    """Build a human-readable substitution map header for the MCP response."""
    if not subs:
        return ""
    lines = ["[SANITIZED]"]
    for sub in subs:
        lines.append(f"  {sub.token} = {sub.original}")
    lines.append("")
    return "\n".join(lines)


def _build_mcp_server(cfg: object, mode_label: str = "mcp"):
    """Build an MCP Server instance with consult_claude tool registered."""
    from mcp.server import Server
    from mcp.types import Tool, TextContent
    import mcp.types as types

    from claude_consultant.claude_client import consult, DEFAULT_MODEL
    from claude_consultant.sanitizer import Sanitizer

    log = logging.getLogger("claude_consultant.server")
    san_log = logging.getLogger("claude_consultant.sanitizer")
    custom = [
        (cp.name, cp.regex, cp.token_prefix)
        for cp in (cfg.custom_patterns or [])  # type: ignore[attr-defined]
    ]
    sanitizer = Sanitizer(custom_patterns=custom or None)
    exchange_log = _ExchangeLog(cfg.log_dir)  # type: ignore[attr-defined]

    configured_model = cfg.model or DEFAULT_MODEL  # type: ignore[attr-defined]

    server = Server("claude-consultant")

    @server.list_tools()
    async def list_tools() -> list[Tool]:
        return [
            Tool(
                name="consult_claude",
                description=(
                    "Escalate to a senior DevOps/SRE engineer (Claude) for help with: "
                    "Linux admin (RHEL/Ubuntu), networking (BGP/OSPF/WireGuard/RouterOS 7), "
                    "Windows via WinRM, Docker, Kubernetes/OKD, CI/CD (TeamCity/Bitbucket), "
                    "Ansible, Terraform, JFrog, Atlassian, Oracle DB, IBM MQ, nginx, "
                    "VMware, observability, and software development. "
                    "Has web search for real docs and troubleshooting. "
                    "Sensitive data (IPs, passwords, tokens, emails, hostnames, paths) "
                    "is automatically sanitized. The response includes a substitution "
                    "map so you can restore original values."
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "problem": {
                            "type": "string",
                            "description": (
                                "The problem to diagnose, the feature to implement, "
                                "or the plan you need. Be specific."
                            ),
                        },
                        "context": {
                            "type": "string",
                            "description": (
                                "Optional: config snippets, error output, "
                                "logs, or existing code that is relevant. "
                                "Sensitive data will be sanitized automatically."
                            ),
                            "default": "",
                        },
                        "model": {
                            "type": "string",
                            "description": (
                                "Optional: override the Claude model. "
                                f"Default: {configured_model}. "
                                "Use 'claude-haiku-4-5' for fast/cheap queries."
                            ),
                            "default": "",
                        },
                    },
                    "required": ["problem"],
                },
            )
        ]

    @server.call_tool()
    async def call_tool(
        name: str, arguments: dict[str, object]
    ) -> list[types.TextContent | types.ImageContent | types.EmbeddedResource]:
        if name != "consult_claude":
            raise ValueError(f"Unknown tool: {name}")

        problem = str(arguments.get("problem", ""))
        context = str(arguments.get("context", ""))
        model_override = str(arguments.get("model", "")).strip()

        if not problem.strip():
            raise ValueError("'problem' must not be empty")

        clean_problem, p_subs = sanitizer.sanitize(problem)
        clean_context, c_subs = sanitizer.sanitize(context)

        all_subs = p_subs + c_subs
        if all_subs:
            for sub in all_subs:
                san_log.info(
                    "sanitized %s at pos %d-%d: replaced %r with %s",
                    sub.pattern_type, sub.start, sub.end, sub.original[:20], sub.token,
                )
        else:
            san_log.debug("no sensitive data detected in request")

        use_model = model_override or configured_model

        log.info(
            "calling Claude API (model=%s, problem len=%d, context len=%d, subs=%d)",
            use_model, len(clean_problem), len(clean_context), len(all_subs),
        )

        t0 = time.perf_counter()
        try:
            answer = await asyncio.to_thread(
                consult,
                problem=clean_problem,
                context=clean_context,
                api_key=cfg.anthropic_api_key,  # type: ignore[attr-defined]
                max_tokens=cfg.max_tokens,  # type: ignore[attr-defined]
                model=use_model,
            )
        except Exception as exc:
            elapsed = time.perf_counter() - t0
            log.error("Claude API call failed: %s", exc)
            exchange_log.record(
                mode=mode_label,
                problem=clean_problem,
                context=clean_context,
                response=None,
                elapsed_s=elapsed,
                n_subs=len(all_subs),
                error=str(exc),
            )
            raise

        elapsed = time.perf_counter() - t0
        log.info("Claude responded (%d chars, %.2fs)", len(answer), elapsed)
        exchange_log.record(
            mode=mode_label,
            problem=clean_problem,
            context=clean_context,
            response=answer,
            elapsed_s=elapsed,
            n_subs=len(all_subs),
        )

        sub_header = _format_substitution_header(all_subs)
        full_response = f"{sub_header}{answer}" if sub_header else answer
        return [TextContent(type="text", text=full_response)]

    return server


def _run_mcp(cfg: object) -> None:
    """Run the MCP stdio server."""
    import mcp.server.stdio

    server = _build_mcp_server(cfg, mode_label="mcp-stdio")

    async def main_async() -> None:
        async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
            await server.run(
                read_stream,
                write_stream,
                server.create_initialization_options(),
            )

    asyncio.run(main_async())


def _run_sse(cfg: object) -> None:
    """Run the MCP SSE server on port 8765 (for Zed, Cline and other MCP clients)."""
    import json as _json
    import uvicorn
    from mcp.server.sse import SseServerTransport

    log = logging.getLogger("claude_consultant.server")
    mcp_server = _build_mcp_server(cfg, mode_label="mcp-sse")
    sse_transport = SseServerTransport("/messages/")

    async def asgi_app(scope, receive, send):
        if scope["type"] == "lifespan":
            while True:
                event = await receive()
                if event["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif event["type"] == "lifespan.shutdown":
                    await send({"type": "lifespan.shutdown.complete"})
                    return
            return

        if scope["type"] != "http":
            return

        path: str = scope.get("path", "")
        method: str = scope.get("method", "GET")

        if path == "/health":
            body = _json.dumps({"status": "ok"}).encode()
            await send({"type": "http.response.start", "status": 200,
                        "headers": [[b"content-type", b"application/json"]]})
            await send({"type": "http.response.body", "body": body, "more_body": False})
            return

        if path == "/sse" and method == "GET":
            try:
                async with sse_transport.connect_sse(scope, receive, send) as streams:
                    await mcp_server.run(
                        streams[0],
                        streams[1],
                        mcp_server.create_initialization_options(),
                    )
            except Exception as exc:
                log.debug("SSE session ended: %s", exc)
            return

        if path.startswith("/messages/") and method == "POST":
            try:
                await sse_transport.handle_post_message(scope, receive, send)
            except Exception as exc:
                log.debug("handle_post_message error (stale session?): %s", exc)
                try:
                    await send({"type": "http.response.start", "status": 400,
                                "headers": [[b"content-type", b"text/plain"]]})
                    await send({"type": "http.response.body",
                                "body": b"Session closed", "more_body": False})
                except Exception:
                    pass
            return

        await send({"type": "http.response.start", "status": 404,
                    "headers": [[b"content-type", b"text/plain"]]})
        await send({"type": "http.response.body", "body": b"Not found", "more_body": False})

    uvicorn.run(asgi_app, host="0.0.0.0", port=8765, log_level="warning")


# Module-level Pydantic models so FastAPI can resolve them via get_type_hints()
try:
    from pydantic import BaseModel as _BaseModel

    class ConsultRequest(_BaseModel):
        problem: str
        context: str = ""
        model: str = ""

    class ConsultResponse(_BaseModel):
        answer: str
        sanitized_fields: int
        substitutions: list[dict[str, str]] = []

except ImportError:
    pass  # pydantic not available in MCP-only installs; HTTP mode will fail at runtime


def make_http_app(cfg: object):  # cfg: Config -> FastAPI
    """Build and return the FastAPI app (does NOT start the server)."""
    from fastapi import FastAPI, Depends, HTTPException, status
    from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

    from claude_consultant.claude_client import consult, DEFAULT_MODEL
    from claude_consultant.sanitizer import Sanitizer

    log = logging.getLogger("claude_consultant.server")
    san_log = logging.getLogger("claude_consultant.sanitizer")
    custom = [
        (cp.name, cp.regex, cp.token_prefix)
        for cp in (cfg.custom_patterns or [])  # type: ignore[attr-defined]
    ]
    sanitizer = Sanitizer(custom_patterns=custom or None)
    exchange_log = _ExchangeLog(cfg.log_dir)  # type: ignore[attr-defined]
    configured_model = cfg.model or DEFAULT_MODEL  # type: ignore[attr-defined]

    app = FastAPI(title="Claude Consultant", version="2.0.0")
    bearer_scheme = HTTPBearer(auto_error=False)

    def verify_token(
        credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    ) -> None:
        expected = cfg.consultant_api_token  # type: ignore[attr-defined]
        if not expected:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="CONSULTANT_API_TOKEN not configured",
            )
        if credentials is None or credentials.credentials != expected:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing Bearer token",
                headers={"WWW-Authenticate": "Bearer"},
            )

    @app.post("/consult", response_model=ConsultResponse)
    async def consult_endpoint(
        req: ConsultRequest,
        _: None = Depends(verify_token),
    ) -> ConsultResponse:
        if not req.problem.strip():
            raise HTTPException(status_code=400, detail="'problem' must not be empty")

        clean_problem, p_subs = sanitizer.sanitize(req.problem)
        clean_context, c_subs = sanitizer.sanitize(req.context)

        all_subs = p_subs + c_subs
        for sub in all_subs:
            san_log.info(
                "sanitized %s at pos %d-%d: replaced %r with %s",
                sub.pattern_type, sub.start, sub.end, sub.original[:20], sub.token,
            )

        use_model = req.model.strip() or configured_model

        log.info(
            "HTTP /consult: model=%s, %d substitutions, problem len=%d",
            use_model, len(all_subs), len(clean_problem),
        )

        t0 = time.perf_counter()
        try:
            answer = consult(
                problem=clean_problem,
                context=clean_context,
                api_key=cfg.anthropic_api_key,  # type: ignore[attr-defined]
                max_tokens=cfg.max_tokens,  # type: ignore[attr-defined]
                model=use_model,
            )
        except Exception as exc:
            elapsed = time.perf_counter() - t0
            log.error("Claude API call failed: %s", exc)
            exchange_log.record(
                mode="http",
                problem=clean_problem,
                context=clean_context,
                response=None,
                elapsed_s=elapsed,
                n_subs=len(all_subs),
                error=str(exc),
            )
            raise HTTPException(status_code=502, detail=f"Claude API error: {exc}")

        elapsed = time.perf_counter() - t0
        log.info("Claude responded (%d chars, %.2fs)", len(answer), elapsed)
        exchange_log.record(
            mode="http",
            problem=clean_problem,
            context=clean_context,
            response=answer,
            elapsed_s=elapsed,
            n_subs=len(all_subs),
        )

        sub_list = [
            {"token": s.token, "original": s.original, "type": s.pattern_type}
            for s in all_subs
        ]
        return ConsultResponse(
            answer=answer, sanitized_fields=len(all_subs), substitutions=sub_list,
        )

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


def _run_http(cfg: object) -> None:
    """Run the FastAPI HTTP server on port 8765."""
    import uvicorn
    app = make_http_app(cfg)
    uvicorn.run(app, host="0.0.0.0", port=8765, log_level="warning")


def main() -> None:
    parser = argparse.ArgumentParser(description="Claude Consultant MCP server")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--http", action="store_true", help="Run HTTP REST server on port 8765")
    group.add_argument("--sse", action="store_true", help="Run MCP SSE server on port 8765 (for Zed/Cline)")
    args = parser.parse_args()

    from claude_consultant.config import Config
    try:
        cfg = Config.from_env()
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        sys.exit(1)

    log = _setup_logging(cfg.log_dir, cfg.log_level)

    if args.sse:
        log.info("Starting claude-consultant in MCP SSE mode on port 8765")
        _run_sse(cfg)
    elif args.http:
        if not cfg.consultant_api_token:
            print("Error: CONSULTANT_API_TOKEN is required for HTTP mode", file=sys.stderr)
            sys.exit(1)
        log.info("Starting claude-consultant in HTTP mode on port 8765")
        _run_http(cfg)
    else:
        log.info("Starting claude-consultant in MCP stdio mode")
        _run_mcp(cfg)


if __name__ == "__main__":
    main()
