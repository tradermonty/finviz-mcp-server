# Access requirements

| Task | What the server needs |
| --- | --- |
| Generate a public screener link or discover field names | No credentials |
| Retrieve Finviz results, fundamentals, news, market data or Finviz SEC lists | Finviz Elite with `FINVIZ_API_KEY` |
| Read EDGAR documents, filing lists or XBRL data directly | `EDGAR_USER_AGENT` with a name and contact email. No Finviz key required |

A tool can appear in the list even if credentials are missing. Use the requested tool when access is unknown. If Finviz rejects authentication, stop repeated calls and offer a public link for supported stock criteria. Label the link as a browser fallback and explain which data or rankings remain unavailable. For a free stock screen, go straight to the public link. For filings without Elite, choose EDGAR when its user agent is configured.

Keep all credentials in the server's local environment or client configuration. Never inspect or echo secrets in tool arguments, links, logs or answers.
