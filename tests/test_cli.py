"""Tests for the CLI entry points."""

from __future__ import annotations

import shutil
import subprocess
from typing import cast
from unittest.mock import MagicMock, patch

import pytest

from beancount_openbanking import cli as cli_module
from beancount_openbanking.providers import (
    Bank,
    BankLink,
    EnableBankingProvider,
)

from tests.fakes import FakeLinkManager


def _run_entry_point(name: str) -> subprocess.CompletedProcess[str]:
    executable = shutil.which(name)
    assert executable is not None, f"entry-point {name!r} not found on PATH"
    return subprocess.run(
        [executable, "--help"],
        capture_output=True,
        text=True,
        check=False,
    )


def _revolut_link() -> BankLink:
    return BankLink(
        id="req-1",
        reference="revolut",
        institution="REVOLUT_REVOGB21",
        status="LN",
        account_count=1,
        created="2024-01-01T12:00:00Z",
        url="https://example.com/auth",
    )


class TestEntryPoints:
    def test_installed_primary_cli_entry_point(self) -> None:
        result = _run_entry_point("beancount-openbanking")

        assert result.returncode == 0
        assert "Open banking CLI for bank link creation and provider inspection" in (
            result.stdout
        )
        assert result.stderr == ""

    def test_installed_gocardless_cli_entry_point(self) -> None:
        result = _run_entry_point("beancount-gocardless")

        assert result.returncode == 0
        assert "GoCardless tools" in result.stdout
        assert result.stderr == ""

    def test_installed_enablebanking_cli_entry_point(self) -> None:
        result = _run_entry_point("beancount-enablebanking")

        assert result.returncode == 0
        assert "Enable Banking tools" in result.stdout
        assert result.stderr == ""


class TestMultiProviderCLI:
    def test_main_without_subcommand_in_non_interactive_mode(self, capsys) -> None:
        exit_code = cli_module.main([])

        captured = capsys.readouterr()
        assert exit_code == 1
        assert (
            "Open banking CLI for bank link creation and provider inspection"
            in captured.out
        )

    def test_gocardless_links_command(self, capsys) -> None:
        fake = FakeLinkManager(links=[_revolut_link()])

        with patch.object(cli_module, "build_gocardless_provider", return_value=fake):
            exit_code = cli_module.main(
                [
                    "gocardless",
                    "--secret-id",
                    "test-id",
                    "--secret-key",
                    "test-key",
                    "links",
                ]
            )

        captured = capsys.readouterr()
        assert exit_code == 0
        assert "revolut" in captured.out

    def test_enablebanking_links_command(self, capsys) -> None:
        fake = FakeLinkManager(
            links=[
                BankLink(
                    id="sess-1",
                    institution="Revolut",
                    status="AUTHORIZED",
                    account_count=1,
                    created="2024-01-01T12:00:00Z",
                )
            ]
        )

        with patch.object(
            cli_module, "build_enablebanking_provider", return_value=fake
        ):
            exit_code = cli_module.main(
                [
                    "enablebanking",
                    "--application-id",
                    "test-app",
                    "--private-key-path",
                    "/path/to/key.pem",
                    "links",
                ]
            )

        captured = capsys.readouterr()
        assert exit_code == 0
        assert "Revolut" in captured.out


class TestDedicatedGoCardlessCLI:
    def test_without_subcommand_in_non_interactive_mode(self, capsys) -> None:
        with (
            patch.object(cli_module.sys.stdin, "isatty", return_value=False),
            patch.object(cli_module, "build_gocardless_provider"),
        ):
            exit_code = cli_module.gocardless_main(
                ["--secret-id", "test-id", "--secret-key", "test-key"]
            )

        captured = capsys.readouterr()
        assert exit_code == 1
        assert "GoCardless tools" in captured.out

    def test_links_command(self, capsys) -> None:
        fake = FakeLinkManager(links=[_revolut_link()])

        with patch.object(cli_module, "build_gocardless_provider", return_value=fake):
            exit_code = cli_module.gocardless_main(
                [
                    "--secret-id",
                    "test-id",
                    "--secret-key",
                    "test-key",
                    "links",
                ]
            )

        captured = capsys.readouterr()
        assert exit_code == 0
        assert "revolut" in captured.out

    def test_config_infers_provider(self, tmp_path) -> None:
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

        captured: dict[str, object] = {}

        def fake_list_links(self) -> None:
            captured["provider_name"] = self.provider.secret_id

        with patch.object(cli_module.Operations, "list_links", fake_list_links):
            exit_code = cli_module.gocardless_main(
                ["--config", str(config_file), "links"]
            )

        assert exit_code == 0
        assert captured["provider_name"] == "test-id"


class TestDedicatedEnableBankingCLI:
    def test_without_subcommand_in_non_interactive_mode(self, capsys) -> None:
        with (
            patch.object(cli_module.sys.stdin, "isatty", return_value=False),
            patch.object(cli_module, "build_enablebanking_provider"),
        ):
            exit_code = cli_module.enablebanking_main(
                [
                    "--application-id",
                    "test-app",
                    "--private-key-path",
                    "/path/to/key.pem",
                ]
            )

        captured = capsys.readouterr()
        assert exit_code == 1
        assert "Enable Banking tools" in captured.out

    def test_links_command(self, capsys) -> None:
        fake = FakeLinkManager(
            links=[
                BankLink(
                    id="sess-1",
                    institution="Hello Bank",
                    status="AUTHORIZED",
                    account_count=1,
                    created="2024-01-01T12:00:00Z",
                )
            ]
        )

        with patch.object(
            cli_module, "build_enablebanking_provider", return_value=fake
        ):
            exit_code = cli_module.enablebanking_main(
                [
                    "--application-id",
                    "test-app",
                    "--private-key-path",
                    "/path/to/key.pem",
                    "links",
                ]
            )

        captured = capsys.readouterr()
        assert exit_code == 0
        assert "Hello Bank" in captured.out

    def test_interactive_create_link_updates_redirect_url(self) -> None:
        provider = FakeLinkManager(
            banks=[Bank(id="BNPAFRPP", name="BNP Paribas", countries=["FR"])],
            redirect_url="http://127.0.0.1:8765/callback",
        )
        cli = cli_module.EnableBankingCLI(cast(EnableBankingProvider, provider))
        bank = Bank(id="BNPAFRPP", name="BNP Paribas", bic="BNPAFRPP", countries=["FR"])

        with (
            patch.object(cli, "_prompt_country", return_value="FR"),
            patch.object(cli, "_prompt_bank", return_value=bank),
            patch.object(cli_module.questionary, "select") as mock_select,
            patch.object(cli_module.questionary, "text") as mock_text,
            patch.object(cli, "create_link") as mock_create_link,
        ):
            mock_select.return_value.ask.return_value = "personal"
            mock_text.side_effect = [
                MagicMock(ask=MagicMock(return_value="90")),
                MagicMock(
                    ask=MagicMock(return_value="http://localhost:9999/custom-callback")
                ),
            ]

            cli.create_link_interactive()

        assert provider.redirect_url == "http://localhost:9999/custom-callback"
        mock_create_link.assert_called_once_with(
            aspsp_name="BNP Paribas",
            aspsp_country="FR",
            callback_host="localhost",
            callback_port=9999,
            psu_type="personal",
            access_days=90,
            open_browser=True,
        )

    def test_interactive_delete_link_uses_bank_links(self) -> None:
        provider = FakeLinkManager(
            links=[BankLink(id="sess-1", institution="Hello Bank")]
        )
        cli = cli_module.EnableBankingCLI(cast(EnableBankingProvider, provider))

        with (
            patch.object(cli_module.questionary, "select") as mock_select,
            patch.object(cli_module.questionary, "confirm") as mock_confirm,
            patch.object(cli, "delete_link") as mock_delete_link,
        ):
            mock_select.return_value.ask.return_value = "Hello Bank — sess-1"
            mock_confirm.return_value.ask.return_value = True

            cli.delete_link_interactive()

        mock_delete_link.assert_called_once_with(link_id="sess-1")


class TestCLIErrorHandling:
    def test_missing_config_is_a_clean_error(self, capsys) -> None:
        exit_code = cli_module.main(
            ["gocardless", "--config", "/nonexistent.yaml", "links"]
        )

        captured = capsys.readouterr()
        assert exit_code == 1
        assert "error: config file not found" in captured.err
        assert "Traceback" not in captured.err

    def test_invalid_yaml_is_a_single_line_error(self, tmp_path, capsys) -> None:
        config_file = tmp_path / "bad.yaml"
        config_file.write_text("provider: [broken\n")

        exit_code = cli_module.main(
            ["gocardless", "--config", str(config_file), "links"]
        )

        captured = capsys.readouterr()
        assert exit_code == 1
        assert captured.err.count("\n") == 1
        assert captured.err.startswith("error: invalid YAML in ")
        assert "line 2, column 1" in captured.err

    def test_version_flag(self, capsys) -> None:
        with pytest.raises(SystemExit) as exc_info:
            cli_module.main(["--version"])

        assert exc_info.value.code == 0
        # %(prog)s is "pytest" under the test runner; assert on the version.
        assert cli_module.__version__ in capsys.readouterr().out
