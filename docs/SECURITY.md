# Security

* **Authentication**: Argon2id hashes; constant-time dummy verification for unknown emails; 15-minute JWT access
  tokens; opaque refresh tokens (SHA-256 at rest) rotated on every use with **reuse detection** that revokes the
  whole token family; logout revokes the family.
* **Authorisation**: roles admin / operator / viewer enforced server-side (`require_role`); the UI only hides
  controls. Cross-organisation access returns 404 (tested).
* **Agents**: per-org enrollment keys (hashed), per-agent revocable tokens (hashed, constant-time compare),
  re-registration revokes the previous token, token file mode 0600.
* **Input handling**: Pydantic schemas with ranges and size caps; timestamps bounded (−7 d…+5 min); request body
  limit (413); uploads validated by extension *and* magic bytes, size-capped, UTF-8 enforced; SQLAlchemy
  parameterised queries; LIKE wildcards escaped.
* **Rate limiting**: token bucket per credential/IP (Redis-backed when available).
* **Headers**: nosniff, frame DENY, no-referrer, restrictive CSP on API responses; CORS allow-list.
* **Secrets**: only from environment; `.env`, `.demo-credentials` git-ignored; settings endpoint never returns
  secrets; logs and log lines are redacted (bearer tokens, passwords, JWTs, AWS keys, `sk-` keys, URL
  credentials) on the agent and again on the server.
* **LLM safety**: untrusted content delimited and sanitised; system prompt forbids following embedded
  instructions; tools read-only and allow-listed; human review cannot be disabled by the model; claims verified
  against evidence (tests include an injected "ignore previous instructions … rm -rf" document).
* **Audit log** for logins, role changes, agent registration/revocation, rule edits, incident actions,
  uploads, model activation.
* **Least privilege**: the agent needs no root; containers run as non-root users.
* **Scope**: OpsMind is a defensive, authorised monitoring tool. It performs no scanning, no remote command
  execution and no automatic remediation.
