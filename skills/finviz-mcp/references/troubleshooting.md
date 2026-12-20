# Troubleshooting

- **No tools visible.** Check that the client has registered and enabled the Finviz MCP server, then reconnect. Installing the skill alone provides instructions. For a local Claude Code free setup, `finviz-mcp-server doctor --free --client claude-code` checks the stdio entry.
- **Authentication failure.** Follow the [access guide](free-vs-elite.md). Explain which variable needs local configuration. Never ask the user to paste a key.
- **Invalid arguments.** Read the live schema, including singular versus plural ticker arguments. For fundamentals, check requested fields with `validate_fields`. Retry only with corrected arguments.
- **Empty output.** Inspect response text for errors even if the MCP call completed. Distinguish provider failure, missing data and a genuine zero-match screen. If a broader search would help, explain the proposed change and keep its results separate.
- **Unavailable or incomplete filings.** Confirm the ticker and date window, then use the identifiers from the EDGAR listing. A filing headline alone cannot substantiate claims about its contents.
