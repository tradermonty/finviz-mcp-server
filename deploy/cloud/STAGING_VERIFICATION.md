# Hosted server staging verification checklist

Obtain owner approval for the staging target and test scope before running live checks.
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

## Approval and execution record

Copy this checklist to the restricted staging run record. The blank template grants no approval.
Record a non-secret reference to the approval, the test window, and the person responsible for recovery.
Confirm the service, Redis and signing keys are isolated from production. Reserve two test users
with separate Elite keys. Enter keys only on the verified staging sign-in page.
Keep access logs, request bodies and query strings out of the evidence.

| Decision | Initial status |
|---|---|
| Target, test window and owner approval | PENDING |
| Permission to rotate keys, roll back and interrupt disposable Redis | PENDING |
| Claude checks 1–8 and disconnect behavior | NOT RUN |
| ChatGPT checks 1–8 and disconnect behavior | NOT RUN |
| Ingress, limits and multi-replica checks 9–14, 20–22 | NOT RUN |
| Operations 15–19 | NOT RUN |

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

## How to collect evidence

- Record one result per check and client. Use `PASS`, `FAIL` or `NOT RUN`.
  The local test suite cannot change these statuses.
- For refresh, set a short staging access lifetime before sign-in. Call the data tool,
  wait beyond that lifetime, then repeat without interactive sign-in. Verify a successful
  refresh grant in redacted counters. A second call alone cannot prove refresh.
- For disconnect, confirm whether each client sent a revocation request. Record UI disconnect
  and server revocation separately. Without a confirmed revocation, leave server revocation
  unverified and use the approved operator cleanup procedure.
- For ingress, compare the documented trusted hop count with observed address counts on
  each permitted path. Record only counts and match results. Verify that the same caller
  shares a limit across replicas and a second test address remains independent.
- For rollback, select a revision that enforces shared revocation and code claims. Keep both
  keys readable until the rotation test completes. If no compatible revision exists, mark
  rollback `NOT RUN`. Use a disposable recovery environment for marker loss.
- After testing restore the approved revision, token lifetimes, limits and ingress settings.
  Confirm Redis recovery, revoke test sessions and remove both test connectors.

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
| 11 | Exceed `FINVIZ_CLOUD_CALLS_PER_MINUTE` as one user, across replicas | Rate-limit error for that user on every replica; another user is unaffected |
| 12 | Exceed `FINVIZ_CLOUD_VERIFY_PER_MINUTE` on `/connect`, across replicas | HTTP 429 without calling Finviz again; another client address is unaffected |
| 13 | Claude and ChatGPT users at the same time | Each client's tokens resolve to their own Finviz key; no cross-user data |
| 14 | Run with more than one replica | A code exchanged on one replica fails on another after first use (atomic Redis claim) |
| 20 | Run two replicas and revoke a session via `/revoke` on one | The access and refresh tokens are refused by both replicas; another user's session works |
| 21 | Operator revokes all tokens for one Finviz key (`app.state.oauth_provider.revoke_user_key`) | Existing tokens for that key are refused on all replicas; a new sign-in after the revocation succeeds |
| 22 | Inspect Redis keys and values after sign-in, tool calls and revocation | Only hashes, random IDs, counters and timestamps; no raw Finviz key or bearer token |

## Operations

| # | Check | Expected |
|---|---|---|
| 15 | Key rotation: prepend a new key to `FINVIZ_CLOUD_TOKEN_KEYS`, keep the old key second, and redeploy | Existing tokens still work until expiry (old key kept second); new tokens use the new key |
| 16 | User disconnect / `/revoke` (client-side) | Connector can no longer call tools with the old access or refresh token (session revoked through both token lifetimes) |
| 17 | Rollback to a revision that honors revocation markers | Service starts, tokens issued by the current keys still verify, revoked tokens stay refused, no spent-code reuse |
| 18 | Redis outage | Code/refresh exchanges fail closed with `invalid_grant`; tool calls are refused; `/connect` returns 503 without calling Finviz; recovery restores all flows |
| 19 | Redis restart with lost markers | Keep traffic paused until state is restored or old token keys are retired on all replicas. Confirm revoked tokens remain refused and new sign-in works |

## Known gaps to record

- Revocation is scoped rather than global: `/revoke` revokes one sign-in session (access + refresh
  pair), and operators can revoke one token ID or every token issued so far for a Finviz key.
  Access tokens expire after 1 hour and refresh tokens after 30 days by default. Prepending a new
  token key while keeping the old key second preserves existing tokens until expiry;
  removing the old key revokes every token encrypted with it. Revocation state is stored in shared Redis
  (hashes, session/token IDs and timestamps only) and survives token-key rotation.
- Tokens issued before this rollout have no session ID; session revocation applies to tokens
  issued after the rollout (legacy tokens fall back to token-ID revocation / user timestamp).
  Record whether all active staging users reconnect.
- A failed Redis lookup or write on `/revoke` returns HTTP 503. Retry after recovery. Operator revocation methods raise on Redis failure.
- Limits are shared through Redis and fail closed: during a Redis outage tool calls are refused,
  `/connect` returns 503, and token checks fail. Record whether this availability trade-off is
  acceptable for the rollout.
- The hosted app uses `MCPServer` 2.x constructor auth and pins `mcp==2.4.0`; record the SDK
  version that passed.

## Local rehearsal

Run `python -m pytest -o addopts="" -q` from `deploy/cloud` with a disposable
`TEST_REDIS_URL`. The loopback test stops before the external redirects. The recovery test
temporarily directs the same app to an unavailable Redis socket. Configuration rollback
uses the same application revision throughout. None verifies deployed ingress, actual
client behavior, Finviz availability, a revision rollback or persistent store recovery.

| Date | Local test revision | MCP SDK | Result | Scope |
|---|---|---|---|---|
| 2026-12-25 | `a87884099573` | 2.4.0 | PASS | 30 hosted tests with disposable Redis 7, simulated callbacks and synthetic data |
| 2026-12-25 | Undeployed | Unverified | NOT RUN | Live checks 1–22 pending target and approval |

## Evidence record (redacted)

Record only `PASS` / `FAIL` / `NOT RUN`, revision, SDK version, and short notes. No keys, tokens, or provider data.

| Date | Revision | SDK | Operator | Checks failed or not run | Notes |
|---|---|---|---|---|---|
| | | | | | |
