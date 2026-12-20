#!/usr/bin/env python3
"""
Convenient entry point to run the Finviz MCP Server
"""

import logging
import os
import sys

# Add project root to Python path
project_root = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, project_root)

from src.server import cli_main  # noqa: E402

logger = logging.getLogger(__name__)


def main() -> None:
    logger.info("Starting Finviz MCP Server...")
    try:
        cli_main()
    except KeyboardInterrupt:
        logger.info("Server stopped by user")
    except Exception as e:
        logger.error("Error starting server: %s", e)
        sys.exit(1)


if __name__ == "__main__":
    main()
