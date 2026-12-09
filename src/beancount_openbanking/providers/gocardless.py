"""GoCardless Bank Account Data provider."""

from __future__ import annotations

import logging
import time
from datetime import date
from typing import Any

import requests

from .base import (
    Account,
    Balance,
    Bank,
    BankLink,
    BookingStatus,
    Transaction,
    normalize_transaction_direction,
)
from ..http import create_cached_session, send_with_rate_limit_retry
from .gocardless_types import (
    GoCardlessAccount,
    GoCardlessBalance,
    GoCardlessTransaction,
    Institution,
    Requisition,
)

logger = logging.getLogger(__name__)

BASE_URL = "https://bankaccountdata.gocardless.com/api/v2"
ENDPOINT_TOKEN_NEW = "/token/new/"
ENDPOINT_ACCOUNTS = "/accounts/{account_id}/"
ENDPOINT_ACCOUNT_BALANCES = "/accounts/{account_id}/balances/"
ENDPOINT_ACCOUNT_TRANSACTIONS = "/accounts/{account_id}/transactions/"
ENDPOINT_INSTITUTIONS = "/institutions/"
ENDPOINT_REQUISITIONS = "/requisitions/"
ENDPOINT_REQUISITION = "/requisitions/{requisition_id}/"


class GoCardlessProvider:
    """Fetch normalized account data through the GoCardless API."""

    def __init__(
        self,
        secret_id: str,
        secret_key: str,
        cache_options: dict[str, Any] | None = None,
        timeout: int = 30,
    ) -> None:
        self.secret_id = secret_id
        self.secret_key = secret_key
        self.timeout = timeout
        self._token: str | None = None
        self._token_expires_at = 0.0
        self.http = create_cached_session(
            cache_options,
            default_cache_name="gocardless",
        )

    @property
    def token(self) -> str:
        """Bearer token, refreshed ~30 seconds before its expiry."""
        if not self._token or time.monotonic() > self._token_expires_at:
            self._refresh_token()
        if self._token is None:  # pragma: no cover - defensive
            raise RuntimeError("GoCardless token refresh did not produce a token")
        return self._token

    def _refresh_token(self) -> None:
        response = self.http.post(
            f"{BASE_URL}{ENDPOINT_TOKEN_NEW}",
            data={"secret_id": self.secret_id, "secret_key": self.secret_key},
            timeout=self.timeout,
        )
        response.raise_for_status()
        data = response.json()
        access = data.get("access")
        if not access:
            raise RuntimeError(
                "GoCardless token endpoint returned no 'access' token; "
                "check your secret_id/secret_key"
            )
        self._token = access
        expires_in = data.get("expires_in", 3600)
        self._token_expires_at = time.monotonic() + expires_in - 30

    def _request(self, method: str, endpoint: str, **kwargs: Any) -> requests.Response:
        response = send_with_rate_limit_retry(
            self.http,
            method,
            f"{BASE_URL}{endpoint}",
            headers={"Authorization": f"Bearer {self.token}"},
            timeout=self.timeout,
            **kwargs,
        )
        response.raise_for_status()
        return response

    def _get(
        self, endpoint: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        return self._request("GET", endpoint, params=params).json()

    def _get_requisitions(self) -> list[dict[str, Any]]:
        return self._get(ENDPOINT_REQUISITIONS).get("results", [])

    def _get_account(self, account_id: str) -> dict[str, Any]:
        return self._get(ENDPOINT_ACCOUNTS.format(account_id=account_id))

    def list_banks(self, country: str | None = None) -> list[Bank]:
        params = {"country": country} if country else None
        raw_institutions = self._get(ENDPOINT_INSTITUTIONS, params=params)
        return [
            Bank(
                id=institution.id,
                name=institution.name,
                bic=institution.bic,
                countries=institution.countries,
                transaction_days=institution.transaction_total_days,
                provider_data=institution.model_dump(),
            )
            for institution in (
                Institution.model_validate(item) for item in raw_institutions
            )
        ]

    def list_links(self) -> list[BankLink]:
        return [
            self._requisition_to_bank_link(requisition)
            for requisition in (
                Requisition.model_validate(item) for item in self._get_requisitions()
            )
        ]

    def _requisition_to_bank_link(self, requisition: Requisition) -> BankLink:
        return BankLink(
            id=requisition.id,
            reference=requisition.reference,
            institution=requisition.institution_id,
            status=requisition.status,
            account_count=len(requisition.accounts),
            created=requisition.created,
            url=requisition.link,
            provider_data=requisition.model_dump(),
        )

    def create_link(
        self,
        *,
        redirect_url: str,
        institution_id: str,
        reference: str,
        user_language: str | None = None,
    ) -> BankLink:
        payload = {
            "redirect": redirect_url,
            "institution_id": institution_id,
            "reference": reference,
        }
        if user_language:
            payload["user_language"] = user_language
        response = self._request("POST", ENDPOINT_REQUISITIONS, data=payload)
        requisition = Requisition.model_validate(response.json())
        return self._requisition_to_bank_link(requisition)

    def delete_link(self, link_id: str) -> None:
        self._request("DELETE", ENDPOINT_REQUISITION.format(requisition_id=link_id))

    def list_accounts(self) -> list[Account]:
        accounts: list[Account] = []
        for requisition in self._get_requisitions():
            for account_id in requisition.get("accounts", []):
                try:
                    raw = self._get_account(account_id)
                except requests.RequestException:
                    logger.warning("Failed to load GoCardless account %s", account_id)
                    continue

                account = GoCardlessAccount.model_validate(raw)
                accounts.append(
                    Account(
                        id=account.id,
                        name=account.name,
                        currency=None,
                        iban=account.iban,
                        provider_data={
                            **raw,
                            "requisition_id": requisition.get("id"),
                            "requisition_reference": requisition.get("reference"),
                            "institution_id": requisition.get("institution_id"),
                        },
                    )
                )
        return accounts

    def get_balances(self, account_id: str) -> list[Balance]:
        raw_response = self._get(
            ENDPOINT_ACCOUNT_BALANCES.format(account_id=account_id)
        )
        balances: list[Balance] = []
        for raw in raw_response.get("balances", []):
            balance = GoCardlessBalance.model_validate(raw)
            balances.append(
                Balance(
                    amount=balance.balance_amount.amount,
                    currency=balance.balance_amount.currency,
                    balance_type=balance.balance_type,
                    reference_date=balance.reference_date,
                    provider_data=raw,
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

        raw_response = self._get(
            ENDPOINT_ACCOUNT_TRANSACTIONS.format(account_id=account_id),
            params=params or None,
        )
        transactions = raw_response.get("transactions", {})

        result: list[Transaction] = []
        for key, status in (
            ("booked", BookingStatus.BOOKED),
            ("pending", BookingStatus.PENDING),
        ):
            result.extend(
                self._normalize_transaction(raw, status)
                for raw in transactions.get(key, [])
            )
        return result

    def _normalize_transaction(
        self,
        raw: dict[str, Any],
        booking_status: BookingStatus,
    ) -> Transaction:
        tx = GoCardlessTransaction.model_validate(raw)

        remittance_information: list[str] = []
        if tx.remittance_information_unstructured:
            remittance_information.append(tx.remittance_information_unstructured)
        remittance_information.extend(tx.remittance_information_unstructured_array)

        return Transaction(
            transaction_id=tx.transaction_id,
            entry_reference=tx.entry_reference,
            booking_date=tx.booking_date,
            value_date=tx.value_date,
            amount=tx.transaction_amount.amount,
            currency=tx.transaction_amount.currency,
            direction=normalize_transaction_direction(tx.credit_debit_indicator),
            booking_status=booking_status,
            remittance_information=remittance_information,
            creditor_name=tx.creditor_name,
            debtor_name=tx.debtor_name,
            provider_data=raw,
        )
