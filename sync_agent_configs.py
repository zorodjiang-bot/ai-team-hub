#!/usr/bin/env python3
"""Root launcher shim for `python sync_agent_configs.py`."""

from ai_team_hub.sync_agent_configs import main

if __name__ == "__main__":
    raise SystemExit(main())
