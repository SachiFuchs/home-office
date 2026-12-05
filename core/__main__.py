"""Allow execution via `python -m core`."""

from __future__ import annotations

import sys

from core.cli.cli_app import main

if __name__ == "__main__":
    raise SystemExit(main())
