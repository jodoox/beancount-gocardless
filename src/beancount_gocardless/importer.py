"""Legacy GoCardless importer, kept for backward compatibility."""

from __future__ import annotations

from pathlib import Path

from beancount_openbanking.config import ImportConfig, load_config
from beancount_openbanking.importer import BankImporter, MetadataRefComparator
from beancount_openbanking.transform import ImportTransform


class ReferenceDuplicatesComparator(MetadataRefComparator):
    """Pre-0.2 name for ``MetadataRefComparator`` (default refs: ["ref"])."""

    def __init__(self, refs: list[str] | None = None) -> None:
        super().__init__(refs if refs is not None else ["ref"])


class GoCardlessTransform(ImportTransform):
    """Legacy GoCardless transform: nordref metadata and cleaned narration."""

    DEFAULT_METADATA_FIELDS = {
        "nordref": "transaction_id",
        "creditorName": "creditor_name",
        "debtorName": "debtor_name",
        "bookingDate": "booking_date",
    }

    def narration(self, transaction) -> str:
        """Override to clean narration strings."""
        narration = super().narration(transaction)
        if narration:
            return " ".join(narration.replace("\\", " ").split())
        return ""


class GoCardlessImporter(BankImporter):
    """Backward compatible GoCardless importer."""

    transform_class = GoCardlessTransform

    def __init__(self, config_filepath: str = "gocardless.yaml") -> None:
        super().__init__(config_filepath=config_filepath)

    def load_config(self, filepath: str) -> ImportConfig:
        self.config = load_config(filepath, default_provider="gocardless")
        return self.config

    def identify(self, filepath: str) -> bool:
        """Identify if the file is a GoCardless config file.

        Backward compatibility: also matches if the filename is gocardless.yaml.
        """
        path = Path(filepath).expanduser().resolve()
        if path.name in ("gocardless.yaml", "gocardless.yml"):
            return True
        return super().identify(filepath)


GoCardLessImporter = GoCardlessImporter

__all__ = ["GoCardlessImporter", "GoCardLessImporter"]
