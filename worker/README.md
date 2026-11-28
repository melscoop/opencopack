# opencopack-claims Worker

Serves https://api.opencopack.com: the public claim endpoint behind /claim/, the one-time
confirmation links (/v/...), the team admin UI (/admin) and the agent JSON API (/api/...).

- Storage: D1 database `opencopack-claims` (schema in `schema.sql`; audit table is append-only via triggers).
- Mail: `send_email` binding (free only to verified destinations, used for team notifications);
  outbound confirmation emails need `RESEND_API_KEY` or Cloudflare Email Sending on Workers Paid.
- Secrets (never in git): SIGNING_KEY, ADMIN_TOKEN_HASH, AGENT_TOKENS (sha256 hashes), optional
  TURNSTILE_SECRET and RESEND_API_KEY. Deploy tooling and plaintext tokens live on the ops box under
  /workspace/mogul/team/ (mode 600). See /workspace/mogul/team/ADMIN_API.md.
- Daily cron 09:17 UTC: deletes claims older than 12 months, expires stale links, prunes rate-limit rows.
