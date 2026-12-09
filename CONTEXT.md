# Domain Glossary

## Core concepts

- **Provider** — A bank data API (GoCardless or Enable Banking) behind the
  `Provider` protocol in `providers/base.py`: `list_accounts`,
  `get_balances`, `get_transactions`. Implementations normalize responses
  into `Account` / `Balance` / `Transaction`.
- **LinkManager** — Protocol for bank-link management (`list_banks`,
  `list_links`, `delete_link`), implemented by both providers and used by
  the CLI. `create_link` is not on the protocol: its parameters differ per
  provider, so each provider declares its own signature.
- **Bank Link** — A GoCardless Requisition or an Enable Banking Session,
  normalized as `BankLink`. The CLI calls both "links".
- **Requisition** (GoCardless) — User-granted authorization linking accounts
  to the application.
- **Session** (Enable Banking) — OAuth authorization session, persisted as
  JSON files (one per session) in the session store directory.
- **Effective Date** — `Transaction.effective_date`: `value_date` if set,
  else `booking_date`. Used for the Beancount entry date and for
  transaction dedup identity.
- **Booking Status** — `booked` (settled) or `pending`.
- **ImportConfig** — Discriminated union (`provider` field) of
  `GoCardlessConfig` / `EnableBankingConfig`, loaded from YAML by
  `load_config()` with env-var expansion and config-relative paths.
  `build_provider(config)` turns it into a Provider.
- **BankImporter** — `beangulp.Importer` glue: loads config, builds the
  provider, delegates entry shaping to an `ImportTransform`.
- **ImportTransform** — Turns fetched `Transaction`/`Balance` objects for
  one configured account into Beancount directives. Subclasses override
  `default_metadata_fields()` / `narration()` (the legacy shim's
  `GoCardlessTransform` does).
- **Legacy Shim** — The `beancount_gocardless` package re-exporting the
  GoCardless importer/client/models under their original names (including
  the historic `GoCardLess*` spellings).

## CLI surface

- **Multi-provider CLI** (`beancount-openbanking`) — `gocardless` and
  `enablebanking` subcommands. Primary CLI, flags required.
- **Dedicated CLIs** (`beancount-gocardless`, `beancount-enablebanking`) —
  Same commands for one provider; omitted flags fall back to interactive
  questionary prompts on a TTY, and `--config` files may omit `provider`.
- All three entry points live in `cli.py`: `Operations` renders normalized
  models as tables; `InteractiveCLI` adds the prompt flows.

## Authentication

- **GoCardless** — Secret ID + Secret Key → bearer token (~1h), refreshed
  automatically by `GoCardlessProvider`.
- **Enable Banking** — Application ID + RSA private key → RS256-signed JWT
  (`auth/jwt_signing.py`), cached until shortly before expiry. OAuth2 flow
  with a local callback server (`auth/callback_server.py`), session
  lifecycle in `auth/session_manager.py`.

## Data flow (import)

```
YAML config → load_config() → ImportConfig → build_provider() → Provider
→ get_transactions() / get_balances()
→ BankImporter.extract() → ImportTransform.import_account() → Beancount entries
```
