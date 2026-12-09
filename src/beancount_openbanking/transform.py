"""Transaction-to-Beancount transformation for configured accounts.

Subclasses override ``DEFAULT_METADATA_FIELDS`` and ``narration`` to
customize output (see the legacy ``GoCardlessTransform``).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from beancount.core import amount, data, flags
from beancount.core.number import D

from .config import ImportConfig, ImportTarget
from .providers import (
    Balance,
    BookingStatus,
    Provider,
    Transaction,
    TransactionDirection,
)

# Lowercased balance_type -> priority (lower wins). Providers disagree on
# casing ("closingBooked" vs "CLOSING"), so lookups are case-insensitive.
_BALANCE_TYPE_PRIORITY: dict[str, int] = {
    "expected": 0,
    "closingbooked": 1,
    "closing": 1,
    "interimbooked": 2,
    "interim": 2,
    "interimavailable": 3,
    "openingbooked": 4,
    "opening": 4,
}

__all__ = ["ImportTransform"]


class ImportTransform:
    """Transform normalized bank data into Beancount directives.

    Instances are bound to an ``ImportConfig``; ``import_account`` handles
    one configured account and returns its (sorted) directives.
    """

    DEFAULT_METADATA_FIELDS: dict[str, str] = {
        "ref": "transaction_id",
        "creditorName": "creditor_name",
        "debtorName": "debtor_name",
        "bookingDate": "booking_date",
    }

    def __init__(self, config: ImportConfig) -> None:
        self.config = config

    @classmethod
    def metadata_refs(cls) -> list[str]:
        """Metadata keys mapped to ``transaction_id``, for beangulp dedup."""
        return [
            key
            for key, value in cls.DEFAULT_METADATA_FIELDS.items()
            if value == "transaction_id"
        ]

    def import_account(
        self,
        provider: Provider,
        account: ImportTarget,
        today: date,
    ) -> data.Entries:
        """Fetch and transform one account's data into directives.

        Directives are returned in fetch order; :class:`~..importer.BankImporter`
        sorts the merged result for all accounts.
        """
        booked_from = today - timedelta(days=account.days_back)
        booked_to = today

        transactions = provider.get_transactions(
            account.id,
            booked_from=booked_from,
            booked_to=booked_to,
        )
        filtered_transactions = self.filter_transactions(
            transactions,
            account.booking_statuses,
        )

        entries: data.Entries = []
        for transaction in filtered_transactions:
            entry = self.create_transaction_entry(
                transaction,
                account.asset_account,
                account.metadata,
                account,
            )
            if entry is not None:
                entries.append(entry)

        balance_entry = self.create_balance_entry(
            account.asset_account,
            provider.get_balances(account.id),
            account.metadata,
            account.preferred_balance_type,
            today=today,
        )
        if balance_entry is not None:
            entries.append(balance_entry)
        return entries

    def filter_transactions(
        self,
        transactions: list[Transaction],
        booking_statuses: list[BookingStatus],
    ) -> list[Transaction]:
        allowed_statuses = set(booking_statuses)
        return [tx for tx in transactions if tx.booking_status in allowed_statuses]

    def add_metadata(
        self,
        transaction: Transaction,
        custom_metadata: dict[str, object],
        account_config: ImportTarget | None = None,
    ) -> dict[str, object]:
        metadata: dict[str, object] = {}

        excluded_keys: list[str] = []
        custom_fields: dict[str, str] = {}
        if account_config is not None:
            excluded_keys = account_config.exclude_default_metadata or []
            custom_fields = account_config.metadata_fields or {}

        field_map = dict(self.DEFAULT_METADATA_FIELDS)
        field_map.update(custom_fields)
        for key in excluded_keys:
            field_map.pop(key, None)

        for output_key, field_name in field_map.items():
            value = self._resolve_transaction_field(transaction, field_name)
            if value is not None:
                metadata[output_key] = value

        metadata.update(custom_metadata)
        return metadata

    def _resolve_transaction_field(
        self,
        transaction: Transaction,
        field_name: str,
    ) -> object:
        if "." not in field_name:
            value = getattr(transaction, field_name, None)
            if value is not None:
                return value

        if transaction.provider_data:
            return self._resolve_dotted_path(transaction.provider_data, field_name)
        return None

    def _resolve_dotted_path(self, root: object, dotted_path: str) -> object:
        """Walk ``provider_data`` by dotted path: dict keys, list indexes."""
        current: Any = root
        for segment in dotted_path.split("."):
            if isinstance(current, dict):
                current = current.get(segment)
            elif isinstance(current, list) and segment.isdigit():
                index = int(segment)
                if index >= len(current):
                    return None
                current = current[index]
            else:
                return None
            if current is None:
                return None

        if isinstance(current, (dict, list)):
            return None
        return current

    def narration(self, transaction: Transaction) -> str:
        return " ".join(part for part in transaction.remittance_information if part)

    def get_payee(self, transaction: Transaction) -> str:
        if transaction.direction == TransactionDirection.CREDIT:
            return transaction.debtor_name or ""
        if transaction.direction == TransactionDirection.DEBIT:
            return transaction.creditor_name or ""
        if D(str(transaction.amount)) >= 0:
            return transaction.debtor_name or transaction.creditor_name or ""
        return transaction.creditor_name or transaction.debtor_name or ""

    def create_transaction_entry(
        self,
        transaction: Transaction,
        asset_account: str,
        custom_metadata: dict[str, object],
        account_config: ImportTarget | None = None,
    ) -> data.Transaction | None:
        transaction_date = transaction.effective_date
        if transaction_date is None:
            return None

        entry_date = date.fromisoformat(transaction_date)

        metadata = self.add_metadata(transaction, custom_metadata, account_config)
        transaction_amount = amount.Amount(
            D(str(transaction.amount)),
            transaction.currency or self.config.currency,
        )
        flag = (
            flags.FLAG_OKAY
            if transaction.booking_status == BookingStatus.BOOKED
            else flags.FLAG_WARNING
        )
        return data.Transaction(
            data.new_metadata("", 0, metadata),
            entry_date,
            flag,
            self.get_payee(transaction),
            self.narration(transaction),
            data.EMPTY_SET,
            data.EMPTY_SET,
            [
                data.Posting(
                    asset_account,
                    transaction_amount,
                    None,
                    None,
                    None,
                    None,
                ),
            ],
        )

    def create_balance_entry(
        self,
        asset_account: str,
        balances: list[Balance],
        custom_metadata: dict[str, object],
        preferred_balance_type: str | None = None,
        today: date | None = None,
    ) -> data.Balance | None:
        if not balances:
            return None

        priority = dict(_BALANCE_TYPE_PRIORITY)
        if preferred_balance_type:
            priority[preferred_balance_type.lower()] = -1
        ordered_balances = sorted(
            balances,
            key=lambda b: priority.get((b.balance_type or "").lower(), 99),
        )
        selected_balance = ordered_balances[0]

        balance_date = (today or date.today()) + timedelta(days=1)
        if selected_balance.reference_date:
            try:
                balance_date = date.fromisoformat(
                    selected_balance.reference_date
                ) + timedelta(days=1)
            except ValueError:
                pass

        distinct_details: list[str] = []
        seen_values: set[str] = set()
        for balance in ordered_balances:
            value = f"{balance.amount} {balance.currency}"
            if value in seen_values:
                continue
            distinct_details.append(f"{balance.balance_type}: {value}")
            seen_values.add(value)

        metadata: dict[str, object] = {"detail": " / ".join(distinct_details)}
        metadata.update(custom_metadata)
        return data.Balance(
            meta=data.new_metadata("", 0, metadata),
            date=balance_date,
            account=asset_account,
            amount=amount.Amount(
                D(str(selected_balance.amount)),
                selected_balance.currency,
            ),
            tolerance=None,
            diff_amount=None,
        )

    def entry_sort_key(self, entry: data.Directive) -> tuple[date, int, str]:
        secondary = 0 if isinstance(entry, data.Transaction) else 1
        if isinstance(entry, data.Transaction):
            subject = entry.postings[0].account if entry.postings else ""
        else:
            subject = getattr(entry, "account", "")
        return entry.date, secondary, subject
