"""One-shot local HTTP server for the Enable Banking OAuth callback."""

from __future__ import annotations

import logging
import threading
import urllib.parse
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer

logger = logging.getLogger(__name__)

DEFAULT_CALLBACK_HOST = "127.0.0.1"
DEFAULT_CALLBACK_PORT = 8765


@dataclass
class CallbackResult:
    """Result from an OAuth callback (code/state on success, error else)."""

    code: str | None = None
    state: str | None = None
    error: str | None = None
    error_description: str | None = None


def wait_for_oauth_callback(
    host: str = DEFAULT_CALLBACK_HOST,
    port: int = DEFAULT_CALLBACK_PORT,
    timeout: int = 300,
) -> CallbackResult:
    """Block until the OAuth callback arrives on ``host:port``.

    Raises TimeoutError on timeout, RuntimeError on error/missing code.
    """
    result = CallbackResult()
    done = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            nonlocal result
            parsed = urllib.parse.urlparse(self.path)
            params = urllib.parse.parse_qs(parsed.query)
            result = CallbackResult(
                code=(params.get("code") or [None])[0],
                state=(params.get("state") or [None])[0],
                error=(params.get("error") or [None])[0],
                error_description=(params.get("error_description") or [None])[0],
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                b"<html><body>Authorization received. You can close this tab.</body></html>"
            )
            done.set()

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer((host, port), Handler)
    logger.debug("OAuth callback server listening on http://%s:%d", host, port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        if not done.wait(timeout=timeout):
            logger.warning("OAuth callback timeout after %d seconds", timeout)
            raise TimeoutError("Timeout waiting for Enable Banking callback")
    finally:
        server.shutdown()
        server.server_close()

    logger.debug(
        "OAuth callback received: state=%s, code=%s",
        result.state,
        "present" if result.code else "none",
    )

    if result.error:
        logger.error("OAuth error: %s - %s", result.error, result.error_description)
        raise RuntimeError(f"{result.error}: {result.error_description}")

    if not result.code:
        logger.error("No authorization code in callback")
        raise RuntimeError("No authorization code received in callback")

    return result
