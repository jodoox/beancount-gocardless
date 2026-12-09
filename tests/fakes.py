"""In-memory provider fake shared by CLI tests.

CLI tests construct the CLI over this fake instead of patching concrete
provider classes.
"""

from __future__ import annotations

from typing import Any

from beancount_openbanking.providers import Bank, BankLink


class FakeLinkManager:
    """In-memory LinkManager: a fake bank directory and a few links."""

    def __init__(
        self,
        banks: list[Bank] | None = None,
        links: list[BankLink] | None = None,
        redirect_url: str | None = None,
    ) -> None:
        self.banks = list(banks) if banks else []
        self.links = list(links) if links else []
        self.redirect_url = redirect_url
        self.created: list[dict[str, Any]] = []
        self.deleted: list[str] = []

    def list_banks(self, country: str | None = None) -> list[Bank]:
        if country is None:
            return list(self.banks)
        return [bank for bank in self.banks if country.upper() in bank.countries]

    def list_links(self) -> list[BankLink]:
        return list(self.links)

    def create_link(self, **params: Any) -> BankLink:
        self.created.append(params)
        link = BankLink(id=f"link-{len(self.created)}", url="https://example.com/auth")
        self.links.append(link)
        return link

    def delete_link(self, link_id: str) -> None:
        self.deleted.append(link_id)
        self.links = [link for link in self.links if link.id != link_id]
