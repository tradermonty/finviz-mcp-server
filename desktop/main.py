"""Start the bundled server using only the extension's settings."""

import os
import sys


def main() -> None:
    # Clients are constructed at import time. Never fall back to a developer's
    # shell credentials or .env when an optional setting is blank or unresolved.
    os.environ["MCP_TRANSPORT"] = "stdio"
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    for name in ("FINVIZ_API_KEY", "EDGAR_USER_AGENT"):
        value = os.environ.pop(f"MCPB_{name}", "").strip()
        if value.startswith("${user_config."):
            value = ""
        # HTTP libraries can include invalid header values in exceptions.
        if value and not (value.isascii() and value.isprintable()):
            print(f"Ignoring {name}: use a single line of ASCII text.", file=sys.stderr)
            value = ""
        os.environ[name] = value

    from src.server import cli_main

    cli_main()


if __name__ == "__main__":
    main()
