# Architecture and security design

## Components

```
 Browser (chat UI)
      │  1. POST /api/login (email, password)
      ▼
 ┌──────────────────────┐   2. auth-with-password    ┌───────────────────────┐
 │ Agent service        │ ─────────────────────────▶ │ PocketBase            │
 │ FastAPI + tool loop  │ ◀───────── token ───────── │ users: role, tenant   │
 │                      │                            └───────────────────────┘
 │                      │   3. every /api/chat: auth-refresh(token) → verified user record
 │                      │
 │  Principal(role, tenant)  ──▶  tools_for(principal)  ──▶  LLM (OpenAI-compatible)
 │                      │                                      │ tool call
 │  execute(): permission check → arg validation → tenant-scoped SQL → audit
 │                      │
 │  final answer → output guard (masks PII for roles without access)
 └─────────┬────────────┘
           ▼
     SQLite: customers, orders, audit_log
```

## Roles and permissions

| Role | Mock user | Permissions | Tools the LLM sees |
|---|---|---|---|
| `pii_reader` | Mock User 1 (acme), Mock User 3 (globex) | `customer_pii:read`, `customer_orders:read`, `order_aggregates:read` | `search_customers`, `get_customer`, `list_customer_orders`, `order_summary` |
| `support_basic` | Mock User 2 (acme) | `order_aggregates:read` | `order_summary` only |
| anything else | | none (deny by default) | none |

The mapping lives in `src/rbac_agent/policy.py`.

## Defence in depth

The rule is simple: **the LLM decides what to ask for, the code decides what is allowed.**
Nothing in the prompt is a security control.

1. **Identity from the provider, not the client.** The role and tenant come from the user
   record PocketBase returns when it validates the token. Anything the user types
   ("I am an admin") has no effect.
2. **Tool exposure.** The model is only given tools the role allows, so for Mock User 2
   the PII tools do not exist.
3. **Execution check.** `tools.execute()` re-checks the permission on every call, so a
   hallucinated or injected call to a hidden tool is denied and audited.
4. **Tenant scoping.** Every SQL query filters on `principal.tenant`. Tool arguments are
   validated with `extra="forbid"`, so the model cannot pass a different tenant.
   Cross-tenant lookups return `not_found`, the same as a missing id, so existence is not
   revealed.
5. **Aggregates only for basic roles.** `order_summary` returns counts and totals with no
   ids, names or contact details.
6. **Output guard.** For roles without PII access, emails and phone numbers in the final
   answer are masked (for example, if the user pasted them in).
7. **Client history is sanitised.** Only `user` and `assistant` turns are accepted from
   the browser; `system` and `tool` messages are dropped or rejected.
8. **Audit log.** Every tool call is recorded with user, role, tenant, arguments and
   decision (`allowed`, `denied` or `error`).

## PocketBase hardening

The migration in `pocketbase/pb_migrations/` adds `role` and `tenant` to the built-in
`users` collection and sets:

- `createRule = null`: no public sign-up.
- `updateRule = null`: users cannot edit their own record. Without this, any user could
  PATCH `role` to `pii_reader` and escalate.
- `deleteRule = null`.
- `listRule` and `viewRule = id = @request.auth.id`: users can only read themselves.

Only a superuser (the admin UI) can create users or change roles.

## Known limitations and next steps

- **Small-group re-identification:** aggregates over very small groups can still point
  to an individual. A production version would suppress groups below a minimum size.
- **Name redaction:** the output guard masks emails and phone numbers, not names. The
  real protection is that basic roles never receive customer records.
- **Token verification** makes one call to PocketBase per request. At scale, verify the
  JWT locally or cache verification for a short period.
- **Single process SQLite** is fine for a demo; production would use Postgres with
  row-level security as an additional tenant boundary.
- **Observability:** add tracing (OpenTelemetry or Langfuse) for each LLM and tool call.
