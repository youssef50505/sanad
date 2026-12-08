"""Where the settings come from: the flags, the environment and ``.sanad.json``.

The order is fixed and documented in the README: addresses from ``--allowed-email``
and from ``SANAD_ALLOWED_EMAILS`` are merged with the addresses in the repository
configuration file. A configuration file that cannot be read is an error rather
than a silent empty list, because the silent version leaves every commit
uncounted with nothing in the output to explain why.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

CONFIG_NAME = ".sanad.json"

ENV_REPO = "SANAD_REPO"
ENV_ALLOWED_EMAILS = "SANAD_ALLOWED_EMAILS"
ENV_HOST = "SANAD_HOST"
ENV_PORT = "SANAD_PORT"
ENV_REFRESH = "SANAD_REFRESH"

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
DEFAULT_REFRESH = 30
MAX_REFRESH = 86_400

_SEPARATORS = re.compile(r"[,;\s]+")


class ConfigError(ValueError):
    """A configuration value that cannot be used as given."""


def split_addresses(value: str) -> list[str]:
    """Addresses out of a comma, semicolon or space separated string."""
    return [part for part in _SEPARATORS.split(value.strip()) if part]


def merge_addresses(*groups: Iterable[str]) -> list[str]:
    """Merge address lists, dropping repeats regardless of case, first spelling wins."""
    seen: set[str] = set()
    merged: list[str] = []
    for group in groups:
        for address in group:
            cleaned = address.strip()
            key = cleaned.lower()
            if not cleaned or key in seen:
                continue
            seen.add(key)
            merged.append(cleaned)
    return merged


def read_config_file(path: Path) -> list[str]:
    """Addresses from a ``.sanad.json``, or an empty list when there is no file."""
    if not path.is_file():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"{path} cannot be read: {exc.strerror or exc}") from exc
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ConfigError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f'{path} must hold a JSON object such as {{"allowed_emails": ["you@example.com"]}}')
    addresses = data.get("allowed_emails", [])
    if not isinstance(addresses, list):
        raise ConfigError(f'{path}: "allowed_emails" must be a list of addresses')
    for address in addresses:
        if not isinstance(address, str):
            raise ConfigError(f'{path}: every entry in "allowed_emails" must be a string')
    return [address.strip() for address in addresses if address.strip()]


def load_allowed_emails(repo: Path, explicit: Iterable[str], config_name: str = CONFIG_NAME) -> list[str]:
    """Addresses from the flags and the environment, plus the repository's config file."""
    return merge_addresses(explicit, read_config_file(Path(repo) / config_name))


def _int_from_env(env: Mapping[str, str], name: str, default: int, minimum: int, maximum: int) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a whole number, not {raw!r}") from exc
    if not minimum <= value <= maximum:
        raise ConfigError("%s must be between %d and %d, not %d" % (name, minimum, maximum, value))
    return value


@dataclass(frozen=True)
class Settings:
    """Defaults for the flags, read from the environment.

    A flag on the command line always wins over the environment, which is what
    makes the same binary usable from a shell, a cron entry and a container.
    """

    repo: str = "."
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    refresh: int = DEFAULT_REFRESH
    allowed_emails: tuple[str, ...] = ()

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        source = os.environ if env is None else env
        repo = source.get(ENV_REPO, "").strip() or "."
        host = source.get(ENV_HOST, "").strip() or DEFAULT_HOST
        return cls(
            repo=repo,
            host=host,
            port=_int_from_env(source, ENV_PORT, DEFAULT_PORT, 1, 65_535),
            refresh=_int_from_env(source, ENV_REFRESH, DEFAULT_REFRESH, 0, MAX_REFRESH),
            allowed_emails=tuple(split_addresses(source.get(ENV_ALLOWED_EMAILS, ""))),
        )
