# ADR-0001 — The legacy GoCardlessClient API may break for a clean LinkManager seam

- Status: accepted
- Date: 2026-08-05
- Deciders: user + architecture review grilling

## Context

The CLI exposes an identical command set (`banks`, `links`, `delete-link`,
`create-link`, `accounts`) for both providers. Behind that surface sit two
concrete classes (`GoCardlessOperations`, `EnableBankingOperations`) reaching
into concrete provider classes with divergent method names:
`list_institutions`/`list_requisitions`/`create_requisition`/`delete_requisition`
on GoCardless versus `list_aspsps`/`list_sessions`/`authorize_interactive`/
`delete_session` on Enable Banking. The `Provider` protocol only declares the
data-fetch methods, so link management has no declared interface.

The fix is a second protocol — the **LinkManager** (providers/base.py) — with
normalized method names and normalized `Bank` / `BankLink` models, implemented
by both providers.

GoCardlessProvider's methods are renamed to the LinkManager names, which breaks
the method-level API of the legacy `beancount_gocardless.GoCardlessClient`
(an alias for `GoCardlessProvider`): `list_institutions`, `list_requisitions`,
`create_requisition`, and `delete_requisition` no longer exist.

## Decision

Rename freely and delete the old method names. Do not keep deprecated aliases
on the provider. The legacy shim package remains, but its class surface
shrinkage is accepted.

Rationale:

- The seam must be provider-neutral; GoCardless-flavoured names would force
  Enable Banking into nonsense vocabulary.
- Nothing in the repo, the docs, or the tests outside the legacy alias depends
  on the old method names.
- The shim already emits a `DeprecationWarning` announcing the rename, so the
  old API is on borrowed time.

## Consequences

- Any external code calling `GoCardlessClient.list_institutions` (or the other
  three renamed methods) breaks without warning.
- The `beancount_gocardless` shim's warning text should be updated to mention
  the renamed methods.
- The seam's interface is the test surface: provider tests assert normalized
  `Bank`/`BankLink` returns; CLI tests use an in-memory fake LinkManager.

## Alternatives considered

- **Deprecated aliases**: keep old names as one-liners delegating to the new
  ones. Rejected — perpetual double vocabulary; drift risk.
- **GoCardless-flavoured interface**: rejected — contradicts normalization.

Addendum (2026 cleanup): the planned rename and its import-time
warnings were cancelled, so the "borrowed time" rationale above no
longer applies -- the break stands, but nothing announces it at runtime.
The 0.2.0 changelog documents it instead.
