#!/usr/bin/env python3
"""Root launcher shim for `python server.py`."""

import argparse
from ai_team_hub.server import run_server

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    a = p.parse_args()
    run_server(host=a.host, port=a.port)
