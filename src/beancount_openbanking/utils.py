"""Small local helpers for dotenv file discovery."""

from __future__ import annotations

from pathlib import Path

__all__ = ["find_dotenv", "read_dotenv"]


def read_dotenv(dotenv_path: str | Path) -> dict[str, str]:
    """Read simple ``KEY=VALUE`` pairs from a dotenv file."""

    values: dict[str, str] = {}
    path = Path(dotenv_path)
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def find_dotenv(start: str | Path | None = None) -> Path | None:
    """Find the nearest ``.env`` file from ``start`` up through parents."""

    current = Path(start or Path.cwd()).resolve()
    if current.is_file():
        current = current.parent
    for directory in [current, *current.parents]:
        candidate = directory / ".env"
        if candidate.is_file():
            return candidate
    return None
