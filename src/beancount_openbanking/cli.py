"""Command-line interface for creating bank links and inspecting accounts.

Backs all three console scripts: ``beancount-openbanking`` (multi-provider,
``main``) and the dedicated ``beancount-gocardless`` / ``beancount-enablebanking``
CLIs, which fall back to interactive prompts when a flag is omitted on a TTY.
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import Any, Callable, Generic, Protocol, Sequence, TypeVar, cast
from urllib.parse import urlparse

import questionary
import requests
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from . import __version__
from .auth.session_manager import (
    DEFAULT_ACCESS_DAYS,
    DEFAULT_CALLBACK_HOST,
    DEFAULT_CALLBACK_PORT,
    DEFAULT_PSU_TYPE,
)
from .config import (
    EnableBankingConfig,
    GoCardlessConfig,
    build_provider,
    load_config,
)
from .providers import (
    Bank,
    BankLink,
    EnableBankingProvider,
    GoCardlessProvider,
    LinkManager,
    Provider,
)

__all__ = [
    "EnableBankingCLI",
    "GoCardlessCLI",
    "Operations",
    "build_enablebanking_provider",
    "build_gocardless_provider",
    "build_parser",
    "enablebanking_main",
    "gocardless_main",
    "main",
]

COMMON_COUNTRIES = ["AT", "BE", "DE", "ES", "FR", "GB", "IE", "IT", "NL", "PT"]

DEFAULT_GOCARDLESS_REDIRECT_URL = "http://localhost"
DEFAULT_ENABLEBANKING_REDIRECT_URL = (
    f"http://{DEFAULT_CALLBACK_HOST}:{DEFAULT_CALLBACK_PORT}/callback"
)


class _CLIProvider(Provider, LinkManager, Protocol):
    """A bank data provider that also manages bank links."""


ProviderT = TypeVar("ProviderT", bound=_CLIProvider)


# Table rendering and prompts


def _render_table(
    console: Console,
    title: str,
    columns: list[str],
    rows: list[list[str]],
    empty_message: str,
) -> None:
    """Render a rich table or a fallback empty message."""
    if not rows:
        console.print(empty_message)
        return
    table = Table(title=title)
    for column in columns:
        table.add_column(column)
    for row in rows:
        table.add_row(*row)
    console.print(table)


def _format_bank_choice(bank: Bank) -> str:
    """Format a bank for interactive selection."""
    details = [bank.id]
    if bank.bic:
        details.append(bank.bic)
    return f"{bank.name} ({', '.join(details)})"


def _default_callback_binding(redirect_url: str) -> tuple[str, int]:
    """Return the local address for the OAuth callback server.

    The callback server always binds to a local address, even when the
    redirect URL is a public endpoint (e.g. an ngrok tunnel).
    """
    parsed = urlparse(redirect_url)
    host = parsed.hostname
    if host in ("localhost", DEFAULT_CALLBACK_HOST, "::1"):
        return host, parsed.port or DEFAULT_CALLBACK_PORT
    return DEFAULT_CALLBACK_HOST, DEFAULT_CALLBACK_PORT


def _prompt_pick(
    console: Console,
    items: list[BankLink],
    question: str,
    confirm_template: str,
) -> BankLink | None:
    """Pick a bank link and confirm a destructive action."""
    if not items:
        console.print("Nothing to choose from.")
        return None

    item_map = {
        f"{link.reference or link.institution or link.id} — {link.id}": link
        for link in items
    }
    selection = questionary.select(
        question,
        choices=[*item_map, "Back"],
    ).ask()
    if selection in {None, "Back"}:
        return None

    item = item_map.get(selection)
    if item is None:
        return None
    if not questionary.confirm(confirm_template.format(item=item)).ask():
        return None
    return item


# Operations: normalized models -> printed tables


class Operations(Generic[ProviderT]):
    """Shared command handlers for both providers."""

    def __init__(
        self,
        provider: ProviderT,
        console: Console | None = None,
    ) -> None:
        self.provider = provider
        self.console = console or Console()

    def list_accounts(self) -> None:
        rows = [
            [
                account.name or "",
                account.id,
                account.iban or "",
                account.currency or "",
                str(account.provider_data.get("institution_id", "")),
                str(account.provider_data.get("requisition_reference", "")),
            ]
            for account in self.provider.list_accounts()
        ]
        _render_table(
            self.console,
            "Accounts",
            ["Name", "Account ID", "IBAN", "Currency", "Institution", "Reference"],
            rows,
            "No linked accounts.",
        )

    def list_banks(self, country: str | None = None, search: str | None = None) -> None:
        banks = self.provider.list_banks(country=country)
        if search:
            needle = search.lower()
            banks = [
                bank
                for bank in banks
                if needle in bank.name.lower()
                or needle in bank.id.lower()
                or needle in (bank.bic or "").lower()
            ]
        banks.sort(key=lambda item: item.name.lower())
        rows = [
            [
                bank.name,
                bank.id,
                bank.bic or "",
                ", ".join(bank.countries),
                bank.transaction_days or "",
            ]
            for bank in banks
        ]
        _render_table(
            self.console,
            "Banks",
            ["Name", "Bank ID", "BIC", "Countries", "Days"],
            rows,
            "No banks found.",
        )

    def list_links(self) -> None:
        links = sorted(
            self.provider.list_links(),
            key=lambda item: item.created or "",
            reverse=True,
        )
        rows = [
            [
                link.reference or "",
                link.id,
                link.institution or "",
                link.status or "",
                str(link.account_count),
                link.created or "",
                link.url or "",
            ]
            for link in links
        ]
        _render_table(
            self.console,
            "Bank Links",
            ["Reference", "ID", "Institution", "Status", "Accounts", "Created", "Link"],
            rows,
            "No bank links found.",
        )

    def delete_link(self, link_id: str) -> None:
        self.provider.delete_link(link_id)
        self.console.print(f"Deleted link {link_id}.")

    def create_link(self, **params: Any) -> BankLink:
        # ``create_link`` parameters are adapter-specific and absent from the
        # LinkManager protocol; the per-provider handlers below build them.
        link = cast(Any, self.provider).create_link(**params)
        if link.url:
            self.console.print(Panel.fit(link.url, title="Authorization URL"))
        else:
            self.console.print(
                f"Created link {link.id} with {link.account_count} account(s)."
            )
        return link


# Interactive flows (questionary)


class InteractiveCLI(Operations[ProviderT]):
    """Interactive menu loop and shared create/delete-link flows."""

    def create_link_interactive(self) -> None:
        country = self._prompt_country()
        if country is None:
            return

        banks = self.provider.list_banks(country=country)
        if not banks:
            self.console.print(f"No banks found for {country}.")
            return

        bank = self._prompt_bank(banks)
        if bank is None:
            return

        details = self._prompt_link_details(bank, country)
        if not details:
            return
        self.create_link(**details)

    def delete_link_interactive(self) -> None:
        links = self.provider.list_links()
        if not links:
            self.console.print("No bank links to delete.")
            return

        picked = _prompt_pick(
            self.console,
            links,
            question="Select link to delete:",
            confirm_template="Delete link {item.id}?",
        )
        if picked is None:
            return
        self.delete_link(link_id=picked.id)

    def _prompt_bank(self, banks: list[Bank]) -> Bank | None:
        bank_map = {_format_bank_choice(bank): bank for bank in banks}
        selection = questionary.autocomplete(
            "Bank:",
            choices=[*bank_map, "Back"],
            ignore_case=True,
        ).ask()
        if selection in {None, "Back"}:
            return None
        return bank_map.get(selection)

    def _prompt_link_details(self, bank: Bank, country: str) -> dict[str, Any] | None:
        raise NotImplementedError

    def run_interactive(self) -> int:
        while True:
            action = questionary.select(
                "What do you want to do?",
                choices=[
                    "List linked accounts",
                    "Browse banks",
                    "List bank links",
                    "Create bank link",
                    "Delete bank link",
                    "Exit",
                ],
            ).ask()

            if action in {None, "Exit"}:
                return 0
            if action == "List linked accounts":
                self.list_accounts()
            elif action == "Browse banks":
                country = self._prompt_country()
                if country:
                    self.list_banks(country=country)
            elif action == "List bank links":
                self.list_links()
            elif action == "Create bank link":
                self.create_link_interactive()
            elif action == "Delete bank link":
                self.delete_link_interactive()

    def _prompt_country(self) -> str | None:
        choice = questionary.select(
            "Country:",
            choices=[*COMMON_COUNTRIES, "Other", "Back"],
        ).ask()
        if choice in {None, "Back"}:
            return None
        if choice == "Other":
            country = questionary.text("Two-letter country code:").ask()
            if not country or not country.strip():
                return None
            return country.strip().upper()
        return choice


class GoCardlessCLI(InteractiveCLI[GoCardlessProvider]):
    """Small GoCardless-only CLI with a questionary front-end."""

    def _prompt_link_details(self, bank: Bank, country: str) -> dict[str, Any] | None:
        reference = questionary.text("Reference:").ask()
        if not reference or not reference.strip():
            return None

        redirect_url = questionary.text(
            "Redirect URL:",
            default=DEFAULT_GOCARDLESS_REDIRECT_URL,
        ).ask()
        if not redirect_url or not redirect_url.strip():
            return None

        return {
            "institution_id": bank.id,
            "reference": reference.strip(),
            "redirect_url": redirect_url.strip(),
        }


class EnableBankingCLI(InteractiveCLI[EnableBankingProvider]):
    """Small Enable Banking-only CLI with a questionary front-end."""

    def _prompt_link_details(self, bank: Bank, country: str) -> dict[str, Any] | None:
        psu_type = questionary.select(
            "PSU type:",
            choices=["personal", "business"],
            default=DEFAULT_PSU_TYPE,
        ).ask()
        if psu_type is None:
            return None

        access_days = questionary.text(
            "Access validity (days):",
            default=str(DEFAULT_ACCESS_DAYS),
            validate=lambda text: text.isdigit() or "Must be a number",
        ).ask()
        if not access_days:
            return None

        redirect_url = questionary.text(
            "Redirect URL:",
            default=self.provider.redirect_url or DEFAULT_ENABLEBANKING_REDIRECT_URL,
        ).ask()
        if not redirect_url or not redirect_url.strip():
            return None
        self.provider.redirect_url = redirect_url.strip()

        callback_host, callback_port = _default_callback_binding(
            self.provider.redirect_url
        )
        self.console.print(f"Starting authorization with {bank.name} ({country})...")
        return {
            "aspsp_name": bank.name,
            "aspsp_country": country,
            "callback_host": callback_host,
            "callback_port": callback_port,
            "psu_type": psu_type,
            "access_days": int(access_days),
            "open_browser": True,
        }


# Provider construction from CLI args / config file


def build_gocardless_provider(
    args: argparse.Namespace,
    parser: argparse.ArgumentParser,
) -> GoCardlessProvider:
    """Build a GoCardless provider from CLI arguments or a config file."""
    if getattr(args, "config", None):
        config = load_config(
            args.config,
            env_files=args.env_file,
            default_provider="gocardless",
        )
        if not isinstance(config, GoCardlessConfig):
            parser.error(f"{args.config} is not a GoCardless config file")
        return cast(GoCardlessProvider, build_provider(config))

    if not args.secret_id or not args.secret_key:
        parser.error(
            "GoCardless credentials are required. Use --config or pass "
            "the provider-specific flags."
        )
    return GoCardlessProvider(
        secret_id=args.secret_id,
        secret_key=args.secret_key,
    )


def build_enablebanking_provider(
    args: argparse.Namespace,
    parser: argparse.ArgumentParser,
) -> EnableBankingProvider:
    """Build an Enable Banking provider from CLI arguments or a config file."""
    if getattr(args, "config", None):
        config = load_config(
            args.config,
            env_files=args.env_file,
            default_provider="enablebanking",
        )
        if not isinstance(config, EnableBankingConfig):
            parser.error(f"{args.config} is not an Enable Banking config file")
        return cast(EnableBankingProvider, build_provider(config))

    if not args.application_id or not args.private_key_path:
        parser.error(
            "Enable Banking credentials are required. Use --config or pass "
            "the provider-specific flags."
        )
    return EnableBankingProvider(
        application_id=args.application_id,
        private_key_path=args.private_key_path,
        redirect_url=args.redirect_url,
        session_store_path=args.session_store_path,
    )


# ---------------------------------------------------------------------------
# Argument parsers
#
# The dedicated CLIs keep create/delete flags optional (interactive prompts
# fill them in); the multi-provider CLI requires them.
# ---------------------------------------------------------------------------


def _add_common_global_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", help="Path to a YAML config file")
    parser.add_argument(
        "--env-file",
        action="append",
        default=[],
        help="Additional .env file loaded before expanding --config",
    )


def _add_country_search(
    parser: argparse.ArgumentParser, *, required: bool = False
) -> None:
    parser.add_argument(
        "--country",
        required=required,
        help="Two-letter country code",
    )
    parser.add_argument("--search", help="Filter by name, institution ID, or BIC")


def _add_gocardless_commands(
    parser: argparse.ArgumentParser, *, interactive: bool
) -> None:
    """Add GoCardless subcommands; ``interactive`` keeps omitted flags optional."""
    required = not interactive
    sub = parser.add_subparsers(dest="command")

    banks = sub.add_parser("banks", help="List banks")
    _add_country_search(banks)

    sub.add_parser("links", help="List bank links")

    delete = sub.add_parser("delete-link", help="Delete a bank link")
    delete.add_argument("--requisition-id", required=required, help="Requisition ID")

    create = sub.add_parser("create-link", help="Create a bank link")
    create.add_argument("--institution-id", required=required, help="Institution ID")
    create.add_argument(
        "--reference", required=required, help="Reference for the new link"
    )
    create.add_argument(
        "--redirect-url",
        default=os.getenv("GOCARDLESS_REDIRECT_URL", DEFAULT_GOCARDLESS_REDIRECT_URL),
        help="Redirect URL",
    )
    create.add_argument("--user-language", help="User language")

    sub.add_parser("accounts", help="List linked accounts")


def _add_enablebanking_commands(
    parser: argparse.ArgumentParser, *, interactive: bool
) -> None:
    """Add Enable Banking subcommands; ``interactive`` keeps omitted flags optional."""
    required = not interactive
    sub = parser.add_subparsers(dest="command")

    banks = sub.add_parser("banks", help="List banks")
    _add_country_search(banks, required=required)

    sub.add_parser("links", help="List bank links")

    delete = sub.add_parser("delete-link", help="Delete a bank link")
    delete.add_argument("--session-id", required=required, help="Session ID")

    create = sub.add_parser("create-link", help="Create a bank link")
    create.add_argument("--country", required=required, help="Two-letter country code")
    create.add_argument("--aspsp-name", required=required, help="ASPSP name")
    create.add_argument(
        "--psu-type",
        default=DEFAULT_PSU_TYPE,
        choices=["personal", "business"],
        help="PSU type",
    )
    create.add_argument(
        "--access-days",
        type=int,
        default=DEFAULT_ACCESS_DAYS,
        help="Access validity in days",
    )
    create.add_argument("--callback-host", help="Callback server host")
    create.add_argument("--callback-port", type=int, help="Callback server port")
    create.add_argument("--no-browser", action="store_true", help="Do not open browser")

    sub.add_parser("accounts", help="List linked accounts")


def _add_gocardless_global_args(parser: argparse.ArgumentParser) -> None:
    _add_common_global_args(parser)
    parser.add_argument(
        "--secret-id",
        default=os.getenv("GOCARDLESS_SECRET_ID"),
        help="GoCardless secret ID",
    )
    parser.add_argument(
        "--secret-key",
        default=os.getenv("GOCARDLESS_SECRET_KEY"),
        help="GoCardless secret key",
    )


def _add_enablebanking_global_args(parser: argparse.ArgumentParser) -> None:
    _add_common_global_args(parser)
    parser.add_argument(
        "--application-id",
        default=os.getenv("ENABLE_BANKING_APPLICATION_ID"),
        help="Enable Banking application ID",
    )
    parser.add_argument(
        "--private-key-path",
        default=os.getenv("ENABLE_BANKING_PRIVATE_KEY_PATH"),
        help="Path to RSA private key (PEM)",
    )
    parser.add_argument(
        "--redirect-url",
        default=os.getenv(
            "ENABLE_BANKING_REDIRECT_URL", DEFAULT_ENABLEBANKING_REDIRECT_URL
        ),
        help="OAuth redirect URL",
    )
    parser.add_argument(
        "--session-store-path",
        default=os.getenv("ENABLE_BANKING_SESSION_STORE_PATH"),
        help="Session storage directory",
    )


def _build_gocardless_parser(*, interactive: bool) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="GoCardless tools")
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    _add_gocardless_global_args(parser)
    _add_gocardless_commands(parser, interactive=interactive)
    return parser


def _build_enablebanking_parser(*, interactive: bool) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Enable Banking tools")
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    _add_enablebanking_global_args(parser)
    _add_enablebanking_commands(parser, interactive=interactive)
    return parser


def build_parser() -> argparse.ArgumentParser:
    """Build the multi-provider CLI parser (one subparser per provider)."""
    parser = argparse.ArgumentParser(
        description="Open banking CLI for bank link creation and provider inspection"
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    subparsers = parser.add_subparsers(dest="provider_name")

    gc = subparsers.add_parser("gocardless", help="GoCardless tools")
    _add_gocardless_global_args(gc)
    _add_gocardless_commands(gc, interactive=False)

    eb = subparsers.add_parser("enablebanking", help="Enable Banking tools")
    _add_enablebanking_global_args(eb)
    _add_enablebanking_commands(eb, interactive=False)

    return parser


# Command execution


def _run_gocardless(
    cli: InteractiveCLI[GoCardlessProvider], args: argparse.Namespace
) -> int | None:
    """Execute one GoCardless command; ``None`` when no command was given."""
    if args.command == "banks":
        cli.list_banks(country=args.country, search=args.search)
    elif args.command == "links":
        cli.list_links()
    elif args.command == "accounts":
        cli.list_accounts()
    elif args.command == "delete-link":
        cli.delete_link(link_id=args.requisition_id)
    elif args.command == "create-link":
        cli.create_link(
            institution_id=args.institution_id,
            reference=args.reference,
            redirect_url=args.redirect_url,
            user_language=args.user_language,
        )
    else:
        return None
    return 0


def _run_enablebanking(
    cli: InteractiveCLI[EnableBankingProvider], args: argparse.Namespace
) -> int | None:
    """Execute one Enable Banking command; ``None`` when no command was given."""
    if args.command == "banks":
        cli.list_banks(country=args.country, search=args.search)
    elif args.command == "links":
        cli.list_links()
    elif args.command == "accounts":
        cli.list_accounts()
    elif args.command == "delete-link":
        cli.delete_link(link_id=args.session_id)
    elif args.command == "create-link":
        host, port = _default_callback_binding(cli.provider.redirect_url)
        cli.create_link(
            aspsp_name=args.aspsp_name,
            aspsp_country=args.country,
            callback_host=args.callback_host or host,
            callback_port=args.callback_port or port,
            psu_type=args.psu_type,
            access_days=args.access_days,
            open_browser=not args.no_browser,
            on_authorization_url=lambda url: cli.console.print(
                Panel.fit(url, title="Authorization URL")
            ),
        )
    else:
        return None
    return 0


# Entry points


def _run_guarded(run: Callable[[], int]) -> int:
    """Run a CLI body, turning expected failures into one-line errors."""
    try:
        return run()
    except (OSError, ValueError, RuntimeError, requests.RequestException) as exc:
        # Collapse multi-line details (pydantic, YAML) onto one line.
        print(f"error: {' '.join(str(exc).split())}", file=sys.stderr)
        return 1


def main(argv: Sequence[str] | None = None) -> int:
    """Run the multi-provider CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)
    return _run_guarded(lambda: _main(args, parser))


def _main(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    if args.provider_name == "gocardless":
        provider = build_gocardless_provider(args, parser)
        cli = GoCardlessCLI(provider)
        result = _run_gocardless(cli, args)
        if result is not None:
            return result
        if sys.stdin.isatty():
            return cli.run_interactive()
    elif args.provider_name == "enablebanking":
        provider = build_enablebanking_provider(args, parser)
        cli = EnableBankingCLI(provider)
        result = _run_enablebanking(cli, args)
        if result is not None:
            return result
        if sys.stdin.isatty():
            return cli.run_interactive()

    parser.print_help()
    return 1


def _run_dedicated(
    parser: argparse.ArgumentParser,
    cli: InteractiveCLI[ProviderT],
    args: argparse.Namespace,
    *,
    execute: Callable[[InteractiveCLI[ProviderT], argparse.Namespace], int | None],
    delete_id: Callable[[argparse.Namespace], str | None],
    create_complete: Callable[[argparse.Namespace], bool],
) -> int:
    """Shared dedicated-CLI flow: interactive fallbacks, then dispatch."""
    if not args.command:
        if sys.stdin.isatty():
            return cli.run_interactive()
        parser.print_help()
        return 1

    if args.command == "delete-link" and not delete_id(args) and sys.stdin.isatty():
        cli.delete_link_interactive()
        return 0
    if (
        args.command == "create-link"
        and not create_complete(args)
        and sys.stdin.isatty()
    ):
        cli.create_link_interactive()
        return 0

    result = execute(cli, args)
    if result is not None:
        return result
    parser.print_help()
    return 1


def gocardless_main(argv: Sequence[str] | None = None) -> int:
    """Run the dedicated GoCardless CLI."""
    parser = _build_gocardless_parser(interactive=True)
    args = parser.parse_args(argv)
    return _run_guarded(
        lambda: _run_dedicated(
            parser,
            GoCardlessCLI(build_gocardless_provider(args, parser)),
            args,
            execute=_run_gocardless,
            delete_id=lambda a: a.requisition_id,
            create_complete=lambda a: bool(a.institution_id and a.reference),
        )
    )


def enablebanking_main(argv: Sequence[str] | None = None) -> int:
    """Run the dedicated Enable Banking CLI."""
    parser = _build_enablebanking_parser(interactive=True)
    args = parser.parse_args(argv)
    return _run_guarded(
        lambda: _run_dedicated(
            parser,
            EnableBankingCLI(build_enablebanking_provider(args, parser)),
            args,
            execute=_run_enablebanking,
            delete_id=lambda a: a.session_id,
            create_complete=lambda a: bool(a.country and a.aspsp_name),
        )
    )
