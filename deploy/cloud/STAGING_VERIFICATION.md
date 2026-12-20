# Hosted server staging verification checklist

Owner-approved verification of the hosted server (`deploy/cloud/`) before a production rollout.
Run every check against a **staging** deployment only. Do not change production as part of this verification.

Automated tests (`deploy/cloud/tests/`) exercise simulated requests. They do not cover the deployed ingress,
real client sign-in, or the actual proxy chain, so complete this checklist manually and record only redacted
pass/fail evidence.

## Rules

- Use a staging service, staging Redis, and staging token keys. Never paste API keys, tokens, or provider
  payloads into the evidence record, issues, or logs.
- Record the deployed revision (git commit), the installed `mcp` SDK version, and the configuration values that
  affect behavior (without secrets).
- A check that could not be run is `NOT RUN`, not `PASS`. Do not treat a successful workflow or HTTP 200 as
  provider health on its own.

## Configuration record

| Item | Value |
|---|---|
| Date / operator | |
| Deployed revision (git SHA) | |
| `mcp` SDK version (`pip show mcp`) | expected `2.4.0` from `deploy/cloud/requirements.txt` |
| `FINVIZ_CLOUD_BASE_URL` | `https://<staging-host>` |
| `FINVIZ_CLOUD_TRUSTED_PROXY_HOPS` | expected `0` (direct) or the number of proxy hops actually appended |
| `FINVIZ_CLOUD_CALLS_PER_MINUTE` | |
| `FINVIZ_CLOUD_VERIFY_PER_MINUTE` | |
| `FINVIZ_CLOUD_ACCESS_TTL` / `FINVIZ_CLOUD_REFRESH_TTL` | |
| Redis | shared, reachable, non-evicting |
| `FINVIZ_API_KEY` unset on the service | must be unset (startup refuses it) |

## Client sign-in and core flows (run for Claude and for ChatGPT)

| # | Check | Expected | Claude | ChatGPT |
|---|---|---|---|---|
| 1 | Add connector `https://<staging-host>/mcp` and start sign-in | `/authorize` redirects to `/connect`; page shows the returning client host | | |
| 2 | Paste a valid Finviz Elite key and submit | Key is verified against Finviz, redirected back with a code, connector finishes sign-in | | |
| 3 | Submit an invalid key | Error page, no key echoed, HTTP 400 | | |
| 4 | Call a data tool (e.g. `get_stock_fundamentals` for `AAPL`) | Tool returns data for the signed-in user's key | | |
| 5 | Call a keyless tool (e.g. `build_finviz_screener_url`) | Returns the public link; no Finviz request | | |
| 6 | Let the access token expire (or use a short `FINVIZ_CLOUD_ACCESS_TTL`) and call a tool again | Refresh token flow succeeds and the tool still uses the same user's key | | |
| 7 | Disconnect and reconnect the connector | A fresh sign-in is required and succeeds | | |
| 8 | Two independent users (A and B) signed in at the same time | Each tool call uses only that user's key; neither key appears in logs or output | | |

## Proxy chain, limits, and client separation

| # | Check | Expected |
|---|---|---|
| 9 | Inspect the `X-Forwarded-For` header shape received by the service | Matches the documented hop count; `FINVIZ_CLOUD_TRUSTED_PROXY_HOPS` equals the appended entry count |
| 10 | Send requests with a spoofed `X-Forwarded-For` prefix | The rate-limit key uses the trusted suffix only; the spoofed prefix does not change it |
| 11 | Exceed `FINVIZ_CLOUD_CALLS_PER_MINUTE` as one user | Rate-limit error for that user; another user is unaffected |
| 12 | Exceed `FINVIZ_CLOUD_VERIFY_PER_MINUTE` on `/connect` | HTTP 429 without calling Finviz again; another client address is unaffected |
| 13 | Claude and ChatGPT users at the same time | Each client's tokens resolve to their own Finviz key; no cross-user data |
| 14 | Run with more than one replica | A code exchanged on one replica fails on another after first use (atomic Redis claim) |

## Operations

| # | Check | Expected |
|---|---|---|
| 15 | Key rotation: prepend a new key to `FINVIZ_CLOUD_TOKEN_KEYS`, keep the old key second, and redeploy | Existing tokens still work until expiry (old key kept second); new tokens use the new key |
| 16 | User disconnect (client-side) | Connector can no longer call tools with the old token; note the server cannot revoke one token individually (see gaps) |
| 17 | Rollback to the previous revision | Service starts, tokens issued by the current keys still verify, no spent-code reuse |
| 18 | Redis outage | Code exchange fails closed with `invalid_grant`; no token is issued; recovery restores exchange |
| 19 | Redis restart with lost markers | No old code can be exchanged after expiry; follow the incident note in `README.md` |

## Known gaps to record

- Individual token revocation is not supported: tokens are stateless and encrypted with `FINVIZ_CLOUD_TOKEN_KEYS`.
  Access tokens expire after 1 hour and refresh tokens after 30 days. Prepending a new key while keeping the old key
  second preserves existing tokens until expiry; removing the old key revokes every token encrypted with it.
  Record whether this is acceptable for the rollout.
- Per-user and per-IP rate limits are per instance, not global.
- The hosted app uses `MCPServer` 2.x constructor auth and pins `mcp==2.4.0`; record the SDK version that passed.

## Evidence record (redacted)

Record only `PASS` / `FAIL` / `NOT RUN`, revision, SDK version, and short notes. No keys, tokens, or provider data.

| Date | Revision | SDK | Operator | Checks failed or not run | Notes |
|---|---|---|---|---|---|
| | | | | | |
