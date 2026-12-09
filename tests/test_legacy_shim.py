"""Tests for the backward-compatibility shim in beancount_gocardless."""

from __future__ import annotations

import warnings

from beancount_gocardless import GoCardLessClient, GoCardLessImporter
from beancount_gocardless.client import GoCardlessClient
from beancount_gocardless.importer import GoCardlessImporter
from beancount_gocardless.importer import ReferenceDuplicatesComparator
from beancount_gocardless.models import (
    Account,
    AccountConfig,
    Balance,
    BookingStatus,
    GoCardlessConfig as ShimGoCardlessConfig,
    Institution,
    Requisition,
    Transaction,
    TransactionDirection,
)
from beancount_openbanking.config import GoCardlessConfig, ImportTarget, ProviderName
from beancount_openbanking.importer import BankImporter as NewBankImporter
from beancount_openbanking.providers.base import (
    Account as NewAccount,
    Balance as NewBalance,
    BookingStatus as NewBookingStatus,
    Transaction as NewTransaction,
    TransactionDirection as NewTransactionDirection,
)
from beancount_openbanking.providers.gocardless import GoCardlessProvider
from beancount_openbanking.providers.gocardless_types import (
    Institution as NewInstitution,
)
from beancount_openbanking.providers.gocardless_types import (
    Requisition as NewRequisition,
)


def test_shim_exports() -> None:
    """Verify that shim exports refer to the correct classes."""
    assert issubclass(GoCardlessImporter, NewBankImporter)
    assert GoCardlessClient is GoCardlessProvider
    assert GoCardLessImporter is GoCardlessImporter
    assert GoCardLessClient is GoCardlessClient
    assert Account is NewAccount
    assert Balance is NewBalance
    assert BookingStatus is NewBookingStatus
    assert Transaction is NewTransaction
    assert TransactionDirection is NewTransactionDirection


def test_shim_import_emits_no_warnings() -> None:
    """Importing the shim is quiet: the planned rename was cancelled."""
    import importlib

    import beancount_gocardless

    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        importlib.reload(beancount_gocardless)

    assert recorded == []


def test_shim_loads_legacy_config_without_provider(tmp_path) -> None:
    """Verify that the shim injects provider=gocardless for legacy configs."""
    config_file = tmp_path / "gocardless.yaml"
    config_file.write_text(
        """
secret_id: test-id
secret_key: test-key
accounts:
  - id: test-account
    asset_account: Assets:Banks:Test
""".strip()
    )

    importer = GoCardlessImporter(config_filepath=str(config_file))
    config = importer.load_config(str(config_file))

    assert isinstance(config, GoCardlessConfig)
    assert config.provider == ProviderName.GOCARDLESS


def test_shim_restores_pre_0_2_names() -> None:
    """Names user code imported from 0.1.x resolve in the shim."""
    assert AccountConfig is ImportTarget
    assert ShimGoCardlessConfig is GoCardlessConfig
    assert Institution is NewInstitution
    assert Requisition is NewRequisition
    assert ReferenceDuplicatesComparator().refs == ["ref"]
