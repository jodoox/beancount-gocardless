"""OAuth authorization flow and session lifecycle for Enable Banking."""

from __future__ import annotations

import logging
import secrets
import webbrowser
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import requests

from .api_client import EnableBankingApiClient
from .callback_server import (
    DEFAULT_CALLBACK_HOST,
    DEFAULT_CALLBACK_PORT,
    wait_for_oauth_callback,
)
from .enablebanking_types import EnableBankingSession
from .session_store import SessionStore

logger = logging.getLogger(__name__)

ENDPOINT_AUTH = "/auth"
ENDPOINT_SESSIONS = "/sessions"
ENDPOINT_SESSION = "/sessions/{session_id}"

DEFAULT_ACCESS_DAYS = 90
DEFAULT_PSU_TYPE = "personal"


class SessionManager:
    """Manages Enable Banking OAuth authorization and session lifecycle.

    Handles the full OAuth flow (start → user authorization → callback →
    session creation) as well as session CRUD and persistence. Composed into
    :class:`beancount_openbanking.providers.enablebanking.EnableBankingProvider`
    for account discovery.
    """

    def __init__(
        self,
        api: EnableBankingApiClient,
        session_store: SessionStore | None,
        redirect_url: str,
    ) -> None:
        self.api = api
        self.session_store = session_store
        self.redirect_url = redirect_url

    def _require_session_store(self) -> SessionStore:
        if self.session_store is None:
            raise RuntimeError(
                "Enable Banking session storage is not configured. "
                "Set session_store_path to a writable directory."
            )
        return self.session_store

    def start_authorization(
        self,
        aspsp_name: str,
        aspsp_country: str,
        state: str,
        psu_type: str = DEFAULT_PSU_TYPE,
        access_days: int = DEFAULT_ACCESS_DAYS,
    ) -> dict[str, Any]:
        """Start authorization; ``state`` is the caller's CSRF token."""
        valid_until = (
            datetime.now(timezone.utc) + timedelta(days=access_days)
        ).isoformat()
        response = self.api.request(
            "POST",
            ENDPOINT_AUTH,
            json={
                "access": {"valid_until": valid_until},
                "aspsp": {"name": aspsp_name, "country": aspsp_country},
                "state": state,
                "redirect_url": self.redirect_url,
                "psu_type": psu_type,
            },
        )
        return response.json()

    def authorize_interactive(
        self,
        aspsp_name: str,
        aspsp_country: str,
        callback_host: str = DEFAULT_CALLBACK_HOST,
        callback_port: int = DEFAULT_CALLBACK_PORT,
        psu_type: str = DEFAULT_PSU_TYPE,
        access_days: int = DEFAULT_ACCESS_DAYS,
        open_browser: bool = True,
        on_authorization_url: Callable[[str], None] | None = None,
    ) -> EnableBankingSession:
        """Run the full OAuth flow; notify via ``on_authorization_url``
        and optionally open the URL in the browser."""
        state = secrets.token_urlsafe(24)
        authorization = self.start_authorization(
            aspsp_name=aspsp_name,
            aspsp_country=aspsp_country,
            state=state,
            psu_type=psu_type,
            access_days=access_days,
        )
        authorization_url = authorization.get("url")
        if not authorization_url:
            raise RuntimeError(
                f"Enable Banking auth response has no 'url': {authorization}"
            )

        if on_authorization_url is not None:
            on_authorization_url(authorization_url)
        if open_browser:
            webbrowser.open(authorization_url)

        result = wait_for_oauth_callback(host=callback_host, port=callback_port)
        if result.state != state:
            raise RuntimeError("OAuth state mismatch - possible CSRF attack")
        if result.error:
            raise RuntimeError(
                f"OAuth authorization failed: {result.error} - {result.error_description}"
            )
        if not result.code:
            raise RuntimeError("No authorization code received")
        return self.create_session_from_code(result.code)

    def create_session_from_code(self, code: str) -> EnableBankingSession:
        """Exchange a code for a session, then re-fetch it in full:
        the POST response is minimal, the GET payload is what callers want."""
        raw = self.api.request("POST", ENDPOINT_SESSIONS, json={"code": code}).json()
        session_id = raw.get("session_id")
        if session_id:
            fresh = self.api.request(
                "GET",
                ENDPOINT_SESSION.format(session_id=session_id),
            ).json()
            raw = {**raw, **fresh}
        session = EnableBankingSession.from_api_response(raw)
        self._require_session_store().save(session)
        return session

    def get_session(self, session_id: str) -> EnableBankingSession:
        """Fetch a single session from the API."""
        raw = self.api.request(
            "GET", ENDPOINT_SESSION.format(session_id=session_id)
        ).json()
        return EnableBankingSession.from_api_response(raw)

    def delete_session(self, session_id: str) -> None:
        """Revoke at the ASPSP (best effort, warning on failure) and
        delete the local copy either way."""
        try:
            self.api.request("DELETE", ENDPOINT_SESSION.format(session_id=session_id))
        except requests.RequestException as exc:
            logger.warning(
                "Failed to revoke session %s at the ASPSP: %s. "
                "Local copy will still be removed.",
                session_id,
                exc,
            )
        self._require_session_store().delete(session_id)

    def list_sessions(self) -> list[EnableBankingSession]:
        """Return all stored sessions, refreshed from the API when possible.

        A successful refresh replaces (and re-saves) the stored copy — the
        API payload is authoritative. If a refresh fails, the stored copy
        is returned in its place and a warning is logged.
        """
        session_store = self._require_session_store()
        sessions: list[EnableBankingSession] = []
        for session in session_store.load_all():
            sid = session.session_id
            if not sid:
                continue
            try:
                fresh = self.get_session(sid)
            except requests.RequestException as exc:
                logger.warning(
                    "Failed to refresh session %s, returning local copy: %s",
                    sid,
                    exc,
                )
                sessions.append(session)
                continue
            session_store.save(fresh)
            sessions.append(fresh)
        return sessions
