# Hosted Finviz MCP server (multi-user)

A remote MCP server that Claude (custom connector) and ChatGPT can connect to
over Streamable HTTP. Each user signs in once with **their own** Finviz Elite
API key. It reuses every tool from the `finviz-mcp-server` package unchanged.

This folder is not part of the PyPI package.

## How keys are handled

```
AI app ──/register, /authorize──▶ server ──▶ /connect page (user pastes key)
                                               │ key checked against Finviz (AAPL)
AI app ◀──code (encrypted, holds key)──────────┘
AI app ──/token + PKCE──▶ access + refresh tokens (encrypted, hold key)
AI app ──/mcp + Bearer──▶ key decrypted for this one tool call only
```

- **No key storage.** The key lives only inside encrypted tokens (Fernet:
  AES-128-CBC + HMAC-SHA256) held by the AI app. Redis stores spent-code IDs, hashed scopes, rate-limit events and revocation markers.
- **One key per call.** Each tool call runs with only the caller's key, via
  `src.request_context`. An operator `FINVIZ_API_KEY` is refused at startup,
  so a missing key can never fall back to someone else's.
- **Redaction.** The per-request key is redacted from logs and error text by
  the package's existing diagnostics.
- **Callback allowlist.** Codes are only ever sent to known AI clients
  (Claude, ChatGPT). Other redirect URIs are rejected at registration.
- **PKCE** is enforced by the MCP SDK.

### Limits and revocation

All replicas share limits and revocation state in `FINVIZ_CLOUD_REDIS_URL`
(see [LIMITS_REVOCATION.md](LIMITS_REVOCATION.md) for the decision and verified
behavior). Only hashes, random token/session IDs, counters and timestamps are
stored; raw Finviz keys and bearer tokens never enter Redis.

- Per-user tool-call limits and per-client-IP `/connect` verification limits use
  shared sliding one-minute windows across replicas.
- `/revoke` (RFC 7009) revokes the access/refresh pair for one sign-in session.
  Operators can also revoke one session, one token ID, or every token issued so
  far for a Finviz key (`app.state.oauth_provider` methods). Access tokens last
  1 hour by default; refresh tokens last 30 days.
- Redis outages fail closed: limits return an error/503, token checks refuse the
  token, and code/refresh exchanges return `invalid_grant`. A failed Redis lookup or write
  on `/revoke` returns HTTP 503. Retry after recovery.
- Changing your Finviz key means reconnecting the connector. Prepending a new
  key while keeping the old key second keeps existing tokens valid until they
  expire; removing the old key invalidates every token encrypted with it.
- The hosted app uses `MCPServer` 2.x constructor auth; `mcp` is pinned in
  `requirements.txt` and the tests fail if an SDK upgrade breaks this.

## Staging verification

Before a production rollout, obtain owner approval and complete the checklist in
[STAGING_VERIFICATION.md](STAGING_VERIFICATION.md) against a staging deployment.
It covers real Claude/ChatGPT sign-in, token refresh and reconnect, independent
users, the trusted proxy chain, request limits, key rotation, rollback and
Redis outage recovery, and records only redacted evidence.

## Configuration

| Variable | Required | Meaning |
|---|---|---|
| `FINVIZ_CLOUD_BASE_URL` | yes | Public https origin, e.g. `https://finviz.mcp.example.com` |
| `FINVIZ_CLOUD_TOKEN_KEYS` | yes | Comma-separated Fernet keys, newest first. Keep in Secret Manager. |
| `FINVIZ_CLOUD_REDIS_URL` | yes | Shared Redis URL for code claims, limits and revocation. Use a secret and TLS (`rediss://`) in production. |
| `FINVIZ_CLOUD_REDIRECT_URIS` | no | Callback allowlist (defaults: Claude and ChatGPT) |
| `FINVIZ_CLOUD_CALLS_PER_MINUTE` | no | Per-user tool calls per minute (default 30) |
| `FINVIZ_CLOUD_TRUSTED_PROXY_HOPS` | no | Number of trusted entries appended to X-Forwarded-For (default 0, socket peer) |
| `FINVIZ_CLOUD_VERIFY_PER_MINUTE` | no | Per-IP `/connect` key-verification attempts per minute (default 10) |
| `FINVIZ_CLOUD_ACCESS_TTL` / `FINVIZ_CLOUD_REFRESH_TTL` | no | Token lifetimes in seconds |
| `EDGAR_USER_AGENT` | no | Enables the SEC EDGAR tools |

Do **not** set `FINVIZ_API_KEY`.

Generate a token key:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## Client address for verification limits

Keep Uvicorn proxy header rewriting disabled. For direct connections leave
`FINVIZ_CLOUD_TRUSTED_PROXY_HOPS=0`. Only enable forwarded addresses when
ingress is restricted to trusted proxies and every path appends the same
number of addresses. Verify the actual header shape before deployment.

- Use `1` for a trusted suffix of `client_ip` (assumed in the example below).
- Use `2` for `client_ip, load_balancer_ip`, as in the
  [Google external Application Load Balancer](https://docs.cloud.google.com/load-balancing/docs/https#x-forwarded-for_header)
  when there are no additional hops. Restrict ingress to that load balancer.

Earlier entries are ignored. Missing or malformed trusted entries share
one fallback limit. Do not mix direct and proxied paths with different
suffix lengths.

## Deploy to Cloud Run

Run from the repository root. Provision a reachable Redis primary and store
its URL in Secret Manager as `finviz-cloud-redis-url`. Give the runtime service
account access to both secrets. Configure VPC egress for private addresses.
All replicas and revisions must share the same durable, non-evicting store.
After PKCE validation, a single atomic SET NX claims the code ID until a minute
past its five-minute lifetime. Duplicate exchanges and store errors fail closed.
If revocation markers are lost, keep traffic paused until durable state is restored or invalidate all previously trusted token keys on every replica and require fresh sign-in. Waiting only for codes to expire leaves outstanding tokens valid. Drain old revisions that do
not enforce single use before enabling the new endpoint.

```bash
PROJECT=your-project REGION=us-west1 SERVICE=finviz-mcp

# 1. Token key in Secret Manager
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode(), end='')" \
  | gcloud secrets create finviz-cloud-token-keys --data-file=- --project "$PROJECT"

# 2. Build and deploy
cat > /tmp/cloudbuild.yaml <<EOF
steps:
- name: gcr.io/cloud-builders/docker
  args: [build, -f, deploy/cloud/Dockerfile, -t, $REGION-docker.pkg.dev/$PROJECT/containers/$SERVICE, .]
images: [$REGION-docker.pkg.dev/$PROJECT/containers/$SERVICE]
EOF
gcloud builds submit --project "$PROJECT" --config /tmp/cloudbuild.yaml .

gcloud run deploy "$SERVICE" --project "$PROJECT" --region "$REGION" \
  --image "$REGION-docker.pkg.dev/$PROJECT/containers/$SERVICE" \
  --allow-unauthenticated \
  --set-secrets FINVIZ_CLOUD_TOKEN_KEYS=finviz-cloud-token-keys:latest,FINVIZ_CLOUD_REDIS_URL=finviz-cloud-redis-url:latest \
  --set-env-vars FINVIZ_CLOUD_BASE_URL=https://YOUR-DOMAIN,FINVIZ_CLOUD_TRUSTED_PROXY_HOPS=1
```

`--allow-unauthenticated` lets AI apps reach the server; the server's own
OAuth protects `/mcp`. Map your domain and set `FINVIZ_CLOUD_BASE_URL` to it.

## Connect

- **Claude**: Settings → Connectors → Add custom connector →
  `https://YOUR-DOMAIN/mcp` → Connect, then paste your Finviz key.
- **ChatGPT**: add the same URL as a connector with OAuth.

## Run locally

Start a local Redis server bound to loopback on port 6379 first.

```bash
pip install -e . -r deploy/cloud/requirements.txt
export FINVIZ_CLOUD_REDIS_URL=redis://127.0.0.1:6379/0
export FINVIZ_CLOUD_BASE_URL=http://127.0.0.1:8080
export FINVIZ_CLOUD_TOKEN_KEYS=$(python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
cd deploy/cloud && uvicorn --factory finviz_cloud.app:create_app --no-proxy-headers --port 8080
```

## Tests

Use a disposable Redis instance. Tests default to database 15 on localhost
port 6379. Set `TEST_REDIS_URL` to override it.

```bash
cd deploy/cloud && pytest
```

The end-to-end test runs the whole sign-in flow against the real MCP SDK
routes and checks that two users' calls each carry only their own key and
that neither key appears in tokens or logs.


The loopback test runs Uvicorn with proxy rewriting and access logs disabled.
It exercises both client callback profiles through HTTP with synthetic Finviz
responses. Redirects stop at the callback boundary. See
[the staging checklist](STAGING_VERIFICATION.md) for the remaining live checks.
