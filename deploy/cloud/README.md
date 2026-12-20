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
  AES-128-CBC + HMAC-SHA256) held by the AI app. The server has no database.
- **One key per call.** Each tool call runs with only the caller's key, via
  `src.request_context`. An operator `FINVIZ_API_KEY` is refused at startup,
  so a missing key can never fall back to someone else's.
- **Redaction.** The per-request key is redacted from logs and error text by
  the package's existing diagnostics.
- **Callback allowlist.** Codes are only ever sent to known AI clients
  (Claude, ChatGPT). Other redirect URIs are rejected at registration.
- **PKCE** is enforced by the MCP SDK.

### Known limits (PoC)

- Tokens cannot be revoked one by one. Access tokens last 1 hour; rotating
  `FINVIZ_CLOUD_TOKEN_KEYS` revokes everything.
- Authorization codes are short-lived (5 min) but not strictly single-use.
- The per-user rate limit is per instance, not global.
- Changing your Finviz key means reconnecting the connector.
- The app attaches auth to FastMCP internals; `mcp` is pinned in
  `requirements.txt` and the tests fail if an SDK upgrade breaks this.

## Configuration

| Variable | Required | Meaning |
|---|---|---|
| `FINVIZ_CLOUD_BASE_URL` | yes | Public https origin, e.g. `https://finviz.mcp.example.com` |
| `FINVIZ_CLOUD_TOKEN_KEYS` | yes | Comma-separated Fernet keys, newest first. Keep in Secret Manager. |
| `FINVIZ_CLOUD_REDIRECT_URIS` | no | Callback allowlist (defaults: Claude and ChatGPT) |
| `FINVIZ_CLOUD_CALLS_PER_MINUTE` | no | Per-user tool calls per minute (default 30) |
| `FINVIZ_CLOUD_ACCESS_TTL` / `FINVIZ_CLOUD_REFRESH_TTL` | no | Token lifetimes in seconds |
| `EDGAR_USER_AGENT` | no | Enables the SEC EDGAR tools |

Do **not** set `FINVIZ_API_KEY`.

Generate a token key:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## Deploy to Cloud Run

Run from the repository root.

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
  --set-secrets FINVIZ_CLOUD_TOKEN_KEYS=finviz-cloud-token-keys:latest \
  --set-env-vars FINVIZ_CLOUD_BASE_URL=https://YOUR-DOMAIN
```

`--allow-unauthenticated` lets AI apps reach the server; the server's own
OAuth protects `/mcp`. Map your domain and set `FINVIZ_CLOUD_BASE_URL` to it.

## Connect

- **Claude**: Settings → Connectors → Add custom connector →
  `https://YOUR-DOMAIN/mcp` → Connect, then paste your Finviz key.
- **ChatGPT**: add the same URL as a connector with OAuth.

## Run locally

```bash
pip install -e . -r deploy/cloud/requirements.txt
export FINVIZ_CLOUD_BASE_URL=http://127.0.0.1:8080
export FINVIZ_CLOUD_TOKEN_KEYS=$(python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
cd deploy/cloud && uvicorn --factory finviz_cloud.app:create_app --port 8080
```

## Tests

```bash
cd deploy/cloud && pytest
```

The end-to-end test runs the whole sign-in flow against the real MCP SDK
routes and checks that two users' calls each carry only their own key and
that neither key appears in tokens or logs.
