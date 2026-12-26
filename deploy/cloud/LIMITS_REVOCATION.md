# Hosted limits and revocation: design decision and verification

Status: accepted design, verified by tests. Production rollout is tracked separately (see
[STAGING_VERIFICATION.md](STAGING_VERIFICATION.md)).

Issue: #143 (follow-up to the per-instance counters and stateless tokens described previously).

## Context

The hosted server (`deploy/cloud/`) used:

- in-memory per-instance rate limits for tool calls and `/connect` key verification;
- no individual token revocation: access tokens expired after 1 hour and refresh tokens after
  30 days, and only rotating `FINVIZ_CLOUD_TOKEN_KEYS` invalidated anything;
- shared Redis only for spent authorization-code IDs.

That meant limits did not hold across replicas, and a leaked or disconnected token stayed valid
until expiry.

## Decision

Use the shared Redis store (`FINVIZ_CLOUD_REDIS_URL`, already required) for both limits and
revocation state. Keep tokens encrypted and stateless; never write raw Finviz keys or raw bearer
tokens to Redis. Replicas share only hashes, random token/session IDs, counters and timestamps.

### Limits across replicas

| Limit | Default | Scope | Window | Behavior |
|---|---:|---|---|---|
| Tool calls | `FINVIZ_CLOUD_CALLS_PER_MINUTE` = 30 | `sha256(Finviz key)` | 60 s sliding | One atomic Redis ZSET script per call; all replicas share the count |
| `/connect` key verification | `FINVIZ_CLOUD_VERIFY_PER_MINUTE` = 10 | hash of trusted client address | 60 s sliding | Counted before calling Finviz; all replicas share the count |
| Authorization code use | single use | sealed code ID | until 61 s past code expiry | Atomic `SET NX` claim; duplicate or failed claim returns `invalid_grant` |

User and client-address scopes are hashed, so the raw Finviz key and raw address do not appear in
Redis. Rate-limit keys carry a TTL of window + 1 s.

### Scoped revocation

Tokens are still Fernet-encrypted with `FINVIZ_CLOUD_TOKEN_KEYS`. New access/refresh pairs carry:

- `jti`: unique ID of that token;
- `sid`: session ID shared by the access and refresh token issued together (preserved across
  refresh);
- `iat_ms`: original sign-in time in milliseconds, retained on refresh so a concurrent refresh cannot move the session past a user revocation.

Revocation state in Redis:

| Scope | Redis key | Written by | TTL | Effect |
|---|---|---|---|---|
| Session (access + refresh pair) | `finviz:revoked:sid:<sid>` | MCP SDK `/revoke` endpoint, or operator `provider.revoke_session(sid)` | longer of the access and refresh lifetimes | Both tokens and any future refresh of that session are refused |
| Single token | `finviz:revoked:jti:<jti>` | Operator `provider.revoke_jti(jti, ttl)` (and legacy tokens on `/revoke`) | remaining token lifetime | Only that token is refused |
| All tokens for one Finviz key issued so far | `finviz:revoked:user:<sha256(key)>` → `revoked_at_ms` | Operator `provider.revoke_user_key(key)` | longer of the access and refresh lifetimes | Tokens with `iat_ms <= revoked_at_ms` are refused; signing in again after that timestamp works |

`/revoke` (RFC 7009, MCP SDK `RevocationOptions(enabled=True)`) is enabled. The SDK calls
`provider.revoke_token(token)`; because access and refresh tokens share `sid`, revoking either
refuses both.

Legacy tokens issued before this change have no `sid`/`iat_ms`: user revocation compares their
`iat` seconds, and `/revoke` falls back to revoking their own `jti` for the remaining lifetime.
Session-level revocation applies to tokens issued after the rollout; users reconnect to obtain a
`sid`.

Operators reach the provider at `app.state.oauth_provider` (the `FinvizOAuthProvider` instance
created by `build_app`). No raw key is stored for user revocation: only `sha256(key)` and a
timestamp.

### Retention, expiry and key rotation

- Every Redis entry has a bounded TTL: rate-limit keys (61 s), spent-code markers (code lifetime +
  61 s), revoked token IDs (remaining token lifetime), revoked sessions and user markers
  (longer of the access and refresh lifetimes).
- Token-key rotation is unchanged: prepend the new Fernet key and keep the old key second so
  existing tokens still decrypt; remove the old key to invalidate every token encrypted with it.
- Revocation state is independent of the Fernet keys (`jti`, `sid`, `sha256(key)` survive
  rotation), so revoked sessions stay revoked when keys rotate. New sign-ins after a user
  revocation have a later `iat_ms` and are accepted.
- No raw provider secret ever enters Redis: user scopes and client scopes are hashed, tokens are
  opaque ciphertext held by the client.

Keep replica clocks synchronized. Retain the previous lifetimes until outstanding tokens expire when shortening TTLs. Do not roll back to a build that ignores revocation markers while its token keys are still trusted.

### Redis outage behavior

The design fails closed when Redis is unavailable:

| Operation | Behavior |
|---|---|
| Tool-call rate limit | Tool call returns an error (`Rate limit service is unavailable`); no tool runs |
| `/connect` key-verification limit | HTTP 503 error page; Finviz is not called |
| Access-token check | Token is refused (`401`); revocation cannot be confirmed |
| Refresh-token exchange | `invalid_grant`; no token is issued |
| Authorization-code exchange | `invalid_grant` (no code is issued or reused) |
| `/revoke` lookup or write | HTTP 503 with Retry-After. Retry after Redis recovers |
| Operator revoke methods | Raise `StoreUnavailableError`; retry after Redis recovers |

Revocation and spent-code markers must live in durable, non-evicting shared Redis (already a
deployment requirement). If Redis loses markers, follow the incident note in [README.md](README.md).

## Verification

The design is covered by `deploy/cloud/tests/test_cloud_app.py` against a real test Redis
(`TEST_REDIS_URL`, default `redis://localhost:6379/15`):

- `test_shared_call_limit_across_instances`: two independent app instances share one per-user
  counter; another user is unaffected.
- `test_shared_verify_limit_across_instances`: two instances share one per-address `/connect`
  counter.
- `test_revoke_session_is_shared_across_instances`: `/revoke` on one instance invalidates the
  access and refresh pair on another; other users are unaffected.
- `test_scoped_revocation_user_and_token_jti`: single-token, session and whole-key revocation,
  including a fresh sign-in after user revocation.
- `test_redis_never_stores_raw_keys_or_tokens`: scans Redis keys/values/members for raw keys and
  tokens.
- `test_store_outage_fails_closed_for_limits_and_revocation`: unreachable Redis fails closed for
  limits, revocation checks and token validation.
- `test_key_rotation_preserves_revocation_state`: rotated key list keeps old tokens decryptable
  and still revoked; removing the old key invalidates them.
- `test_revoke_outage_requires_retry` verifies both lookup and write failures and successful retry.
- Existing OAuth/PKCE flow, code-claim race across instances, per-request key isolation and
  pinned `mcp==2.4.0` tests continue to pass.

Production rollout is separate: complete the staging checklist before deploying.
