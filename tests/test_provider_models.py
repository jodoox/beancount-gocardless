"""Tests for normalized provider model behavior worth pinning down."""

from __future__ import annotations

from beancount_openbanking.providers import (
    BookingStatus,
    Transaction,
)


class TestEffectiveDate:
    """Entry-date precedence: value_date wins, booking_date is the fallback."""

    def test_effective_date_prefers_value_date(self) -> None:
        transaction = Transaction(
            amount="10.00",
            currency="EUR",
            booking_date="2024-01-15",
            value_date="2024-01-16",
            booking_status=BookingStatus.BOOKED,
        )

        assert transaction.effective_date == "2024-01-16"

    def test_effective_date_falls_back_to_booking_date(self) -> None:
        transaction = Transaction(
            amount="10.00",
            currency="EUR",
            booking_date="2024-01-15",
            booking_status=BookingStatus.BOOKED,
        )

        assert transaction.effective_date == "2024-01-15"

    def test_effective_date_none_without_dates(self) -> None:
        transaction = Transaction(
            amount="10.00",
            currency="EUR",
            booking_status=BookingStatus.BOOKED,
        )

        assert transaction.effective_date is None
