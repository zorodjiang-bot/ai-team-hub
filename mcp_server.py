#!/usr/bin/env python3
"""Root launcher shim for `python mcp_server.py` (delegates to `ai_team_hub.mcp_server`)."""

from ai_team_hub.mcp_server import serve_stdio

if __name__ == "__main__":
    raise SystemExit(serve_stdio())
