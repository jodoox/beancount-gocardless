"""Enable Banking provider."""

from __future__ import annotations

import logging
import time
from datetime import date
from typing import Any, Callable

import requests
from pydantic import ValidationError

from ..auth.api_client import EnableBankingApiClient
from ..auth.enablebanking_types import (
    EnableBankingAccountDetail,
    EnableBankingAspsp,
    EnableBankingBalance,
    EnableBankingSession,
    EnableBankingTransaction,
)
from ..auth.jwt_signing import JWT_TTL_SECONDS, build_auth_headers
from ..auth.session_manager import (
    DEFAULT_ACCESS_DAYS,
    DEFAULT_CALLBACK_HOST,
    DEFAULT_CALLBACK_PORT,
    DEFAULT_PSU_TYPE,
    SessionManager,
)
from ..auth.session_store import SessionStore
from .base import (
    Account,
    Balance,
    Bank,
    BankLink,
    BookingStatus,
    Transaction,
    normalize_booking_status,
    normalize_transaction_direction,
)
from ..http import create_cached_session

logger = logging.getLogger(__name__)

ENDPOINT_ASPSPS = "/aspsps"
ENDPOINT_ACCOUNT_BALANCES = "/accounts/{account_id}/balances"
ENDPOINT_ACCOUNT_TRANSACTIONS = "/accounts/{account_id}/transactions"

# Re-sign the JWT this many seconds before its actual expiry, so a token
# never goes stale mid-request.
_AUTH_HEADER_SAFETY_MARGIN_SECONDS = 60


class EnableBankingProvider:
    """Fetch normalized account data through Enable Banking."""

    def __init__(
        self,
        application_id: str,
        private_key_path: str,
        redirect_url: str,
        session_store_path: str | None = None,
        cache_options: dict[str, Any] | None = None,
        timeout: int = 30,
    ) -> None:
        self.application_id = application_id
        self.private_key_path = private_key_path
        self.redirect_url = redirect_url
        self.http = create_cached_session(
            cache_options,
            default_cache_name="enablebanking",
        )
        self.api = EnableBankingApiClient(
            http=self.http,
            build_headers=self._build_headers,
            timeout=timeout,
        )
        self.session_manager = SessionManager(
            api=self.api,
            session_store=(
                SessionStore(session_store_path)
                if session_store_path is not None
                else None
            ),
            redirect_url=redirect_url,
        )
        self._auth_headers: dict[str, str] | None = None
        self._auth_headers_expiry = 0.0

    def _build_headers(self) -> dict[str, str]:
        """Return signed auth headers, re-signed only when near expiry.

        Signing reads the RSA key from disk and performs an RSA operation;
        doing that once per TTL instead of once per request keeps the
        request path cheap.
        """
        now = time.monotonic()
        headers = self._auth_headers
        if headers is None or now >= self._auth_headers_expiry:
            headers = build_auth_headers(
                self.application_id,
                self.private_key_path,
            )
            self._auth_headers = headers
            self._auth_headers_expiry = (
                now + JWT_TTL_SECONDS - _AUTH_HEADER_SAFETY_MARGIN_SECONDS
            )
        return headers

    def list_links(self) -> list[BankLink]:
        """Return all stored sessions as normalized bank links."""
        return [
            self._session_to_bank_link(session)
            for session in self.session_manager.list_sessions()
        ]

    def _session_to_bank_link(self, session: EnableBankingSession) -> BankLink:
        aspsp = session.aspsp
        return BankLink(
            id=session.session_id or "",
            reference=None,
            institution=aspsp.name if aspsp else None,
            status=session.status,
            account_count=len(session.accounts),
            created=session.authorized,
            url=None,
            provider_data=session.model_dump(),
        )

    def delete_link(self, link_id: str) -> None:
        """Delete a session locally and revoke it at the ASPSP.

        Delegates to :class:`~..auth.session_manager.SessionManager`.
        """
        self.session_manager.delete_session(link_id)

    def create_link(
        self,
        *,
        aspsp_name: str,
        aspsp_country: str,
        callback_host: str = DEFAULT_CALLBACK_HOST,
        callback_port: int = DEFAULT_CALLBACK_PORT,
        psu_type: str = DEFAULT_PSU_TYPE,
        access_days: int = DEFAULT_ACCESS_DAYS,
        open_browser: bool = True,
        on_authorization_url: Callable[[str], None] | None = None,
    ) -> BankLink:
        """Run the OAuth authorization flow interactively.

        Delegates to :class:`~..auth.session_manager.SessionManager`.
        """
        session = self.session_manager.authorize_interactive(
            aspsp_name=aspsp_name,
            aspsp_country=aspsp_country,
            callback_host=callback_host,
            callback_port=callback_port,
            psu_type=psu_type,
            access_days=access_days,
            open_browser=open_browser,
            on_authorization_url=on_authorization_url,
        )
        return self._session_to_bank_link(session)

    def list_banks(self, country: str | None = None) -> list[Bank]:
        if country is None:
            raise ValueError("Enable Banking requires a country to list banks")
        raw_banks = (
            self.api.request("GET", ENDPOINT_ASPSPS, params={"country": country})
            .json()
            .get("aspsps", [])
        )
        banks: list[Bank] = []
        for raw in raw_banks:
            aspsp = EnableBankingAspsp.model_validate(raw)
            banks.append(
                Bank(
                    id=aspsp.uid or "",
                    name=aspsp.name or aspsp.service_name or "",
                    bic=aspsp.bic,
                    countries=[(aspsp.country or country).upper()],
                    provider_data=raw,
                )
            )
        return banks

    def list_accounts(self) -> list[Account]:
        sessions = self.session_manager.list_sessions()
        if not sessions:
            return []

        result: list[Account] = []
        seen_uids: set[str] = set()

        for session in sessions:
            data_by_uid = {detail.uid: detail for detail in session.accounts_data}

            for uid in session.accounts:
                if uid in seen_uids:
                    continue
                seen_uids.add(uid)

                detail = data_by_uid.get(uid)
                if not detail or not detail.name:
                    try:
                        resp = self.api.request("GET", f"/accounts/{uid}/details")
                        detail = EnableBankingAccountDetail.model_validate(resp.json())
                    except (requests.RequestException, ValidationError) as exc:
                        logger.debug("Could not fetch details for %s: %s", uid, exc)
                        detail = None

                if detail:
                    result.append(
                        Account(
                            id=uid,
                            name=detail.name,
                            currency=detail.currency,
                            iban=detail.account_id.iban if detail.account_id else None,
                            provider_data=detail.model_dump(),
                        )
                    )
                else:
                    result.append(Account(id=uid))

        return result

    def get_balances(self, account_id: str) -> list[Balance]:
        raw_response = self.api.request(
            "GET",
            ENDPOINT_ACCOUNT_BALANCES.format(account_id=account_id),
        ).json()
        balances: list[Balance] = []
        for raw in raw_response.get("balances", []):
            balance = EnableBankingBalance.model_validate(raw)
            balances.append(
                Balance(
                    amount=balance.balance_amount.amount,
                    currency=balance.balance_amount.currency,
                    balance_type=balance.balance_type,
                    reference_date=balance.reference_date,
                    provider_data=balance.model_dump(),
                )
            )
        return balances

    def get_transactions(
        self,
        account_id: str,
        booked_from: date | None = None,
        booked_to: date | None = None,
    ) -> list[Transaction]:
        params: dict[str, str] = {}
        if booked_from:
            params["date_from"] = booked_from.isoformat()
        if booked_to:
            params["date_to"] = booked_to.isoformat()

        transactions: list[Transaction] = []
        seen_transactions: set[tuple[str | None, str | None, str, str, str | None]] = (
            set()
        )
        continuation_key: str | None = None
        while True:
            current = dict(params)
            if continuation_key:
                current["continuation_key"] = continuation_key

            raw_response = self.api.request(
                "GET",
                ENDPOINT_ACCOUNT_TRANSACTIONS.format(account_id=account_id),
                params=current or None,
            ).json()

            for raw in raw_response.get("transactions", []):
                transaction = self._normalize_transaction(raw)
                identity = (
                    transaction.transaction_id,
                    transaction.entry_reference,
                    transaction.amount,
                    transaction.currency,
                    transaction.effective_date,
                )
                if identity in seen_transactions:
                    continue
                seen_transactions.add(identity)
                transactions.append(transaction)

            continuation_key = raw_response.get("continuation_key")
            if not continuation_key:
                break

        return transactions

    def _normalize_transaction(self, raw: dict[str, Any]) -> Transaction:
        tx = EnableBankingTransaction.model_validate(raw)

        remittance_information = list(tx.remittance_information)
        if not remittance_information and tx.remittance_information_unstructured:
            remittance_information = [tx.remittance_information_unstructured]
        if not remittance_information and tx.remittance_information_unstructured_array:
            remittance_information = list(tx.remittance_information_unstructured_array)

        return Transaction(
            transaction_id=tx.transaction_id,
            entry_reference=tx.entry_reference,
            booking_date=tx.booking_date,
            value_date=tx.value_date,
            amount=tx.transaction_amount.amount,
            currency=tx.transaction_amount.currency,
            direction=normalize_transaction_direction(tx.credit_debit_indicator),
            booking_status=normalize_booking_status(
                tx.status,
                default=BookingStatus.BOOKED,
            ),
            remittance_information=remittance_information,
            creditor_name=tx.creditor_name,
            debtor_name=tx.debtor_name,
            provider_data=raw,
        )
