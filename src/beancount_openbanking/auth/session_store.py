"""Session storage for Enable Banking API sessions.

Sessions are persisted as individual JSON files in a directory, keyed by
session_id. This allows multiple bank authorizations (e.g. personal and
business accounts at the same ASPSP) without overwriting existing sessions.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from .enablebanking_types import EnableBankingSession

logger = logging.getLogger(__name__)


class SessionStore:
    """Directory-based storage for Enable Banking session data.

    Each session is saved as a separate JSON file named ``{session_id}.json``
    inside the configured directory.

    """

    def __init__(self, path: str) -> None:
        self.path = Path(path)

    def _file_path(self, session_id: str) -> Path:
        return self.path / f"{session_id}.json"

    def save(self, session: EnableBankingSession) -> None:
        """Persist atomically (temp file + ``os.replace``) so a crash
        mid-write cannot leave a truncated session behind.

        Args:
            session: Session data. Must contain a ``session_id``.
        """
        session_id = session.session_id
        if not session_id:
            raise ValueError("session data must contain 'session_id'")

        self.path.mkdir(parents=True, exist_ok=True)
        file_path = self._file_path(session_id)
        logger.debug("Persisting session to: %s", file_path)
        tmp_path = file_path.with_name(f"{file_path.name}.tmp")
        try:
            tmp_path.write_text(
                session.model_dump_json(by_alias=True, indent=2),
                encoding="utf-8",
            )
            os.replace(tmp_path, file_path)
        except OSError:
            tmp_path.unlink(missing_ok=True)
            raise

    def load_all(self) -> list[EnableBankingSession]:
        """Load all stored sessions, skipping unreadable files."""
        sessions: list[EnableBankingSession] = []
        if not self.path.exists():
            return sessions

        for file_path in sorted(self.path.glob("*.json")):
            try:
                raw = json.loads(file_path.read_text(encoding="utf-8"))
                sessions.append(EnableBankingSession.model_validate(raw))
            except (json.JSONDecodeError, OSError, ValueError):
                logger.warning("Skipping unreadable session file: %s", file_path)

        return sessions

    def delete(self, session_id: str) -> None:
        """Remove a session."""
        file_path = self._file_path(session_id)
        if file_path.exists():
            file_path.unlink()
