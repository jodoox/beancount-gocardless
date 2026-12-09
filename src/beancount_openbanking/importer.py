"""Beancount importer for normalized bank data providers.

``BankImporter`` owns the beangulp integration surface (config loading,
file identification, account resolution, entry dedup) and delegates
transaction shaping to an :class:`~..transform.ImportTransform` subclass.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import beangulp
from beancount.core import data

from .config import (
    ImportConfig,
    build_provider,
    load_config,
)
from .providers import Provider
from .transform import ImportTransform

__all__ = ["BankImporter"]


class MetadataRefComparator:
    """Compare Beancount transactions by configured metadata references."""

    def __init__(self, refs: list[str]) -> None:
        self.refs = refs

    def __call__(self, entry1: data.Transaction, entry2: data.Transaction) -> bool:
        entry1_refs = {entry1.meta[ref] for ref in self.refs if ref in entry1.meta}
        entry2_refs = {entry2.meta[ref] for ref in self.refs if ref in entry2.meta}
        return bool(entry1_refs & entry2_refs)


class BankImporter(beangulp.Importer):
    """Import transactions from a configured provider into Beancount."""

    transform_class: type[ImportTransform] = ImportTransform

    def __init__(self, config_filepath: str = "openbanking.yml") -> None:
        self.config_filepath = Path(config_filepath).expanduser().resolve()
        self.config: ImportConfig | None = None
        self._provider: Provider | None = None
        if "cmp" not in self.__class__.__dict__:
            # The parent beangulp.Importer declares ``cmp`` as a staticmethod;
            # we replace it with a callable instance for metadata comparison.
            self.cmp = self._build_cmp()  # ty: ignore[invalid-assignment]

    def _build_cmp(self) -> MetadataRefComparator:
        refs = self.transform_class.metadata_refs()
        return MetadataRefComparator(refs if refs else ["ref"])

    @property
    def provider(self) -> Provider:
        if self.config is None:
            raise ValueError("Config not loaded. Call load_config() first.")
        if self._provider is None:
            self._provider = build_provider(self.config)
        return self._provider

    def identify(self, filepath: str) -> bool:
        return Path(filepath).expanduser().resolve() == self.config_filepath

    def account(self, filepath: str) -> str:
        config = self.config or self.load_config(filepath)
        return config.accounts[0].asset_account if config.accounts else ""

    def load_config(self, filepath: str) -> ImportConfig:
        self.config = load_config(filepath)
        self._provider = None
        return self.config

    def extract(
        self,
        filepath: str,
        existing: data.Entries | None = None,
    ) -> data.Entries:
        config = self.load_config(filepath)

        transform = self.transform_class(config)
        entries: data.Entries = []
        today = date.today()
        provider = self.provider
        for account in config.accounts:
            entries.extend(transform.import_account(provider, account, today))
        entries.sort(key=transform.entry_sort_key)
        return entries
