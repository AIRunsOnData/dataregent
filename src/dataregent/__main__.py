"""Entry point: `dataregent` or `python -m dataregent` starts the MCP server on stdio."""

from __future__ import annotations

import logging
import sys

from dataregent.config import ConfigError, load_settings
from dataregent.server import build_server


def main() -> None:
    # MCP uses stdout for the protocol, so logs must go to stderr.
    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    try:
        settings = load_settings()
    except ConfigError as exc:
        # A config mistake should read as one clear line, not a traceback.
        sys.exit(f"dataregent: {exc}")
    build_server(settings).run()


if __name__ == "__main__":
    main()
