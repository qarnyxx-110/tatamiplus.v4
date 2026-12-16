"""Cross-process OTP send throttling for a single cPanel host.

The state is stored outside the public document root and protected by a POSIX
advisory file lock. This avoids per-process LocMemCache counters on Passenger.
For multi-host deployments, replace this backend with a shared atomic store
such as Redis.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import tempfile
import time
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

WINDOW_SECONDS = 60 * 60
COOLDOWN_SECONDS = 60
MAX_SENDS_PER_WINDOW = 5
MAX_TRACKED_IDENTITIES = 20000


class RateLimitExceeded(Exception):
    """The phone number or IP has reached the OTP send limit."""


def _identity_digest(scope: str, value: str) -> str:
    return hashlib.sha256(f"{scope}:{value}".encode("utf-8")).hexdigest()


def _private_directory() -> Path:
    configured = getattr(
        settings,
        "OTP_RATE_LIMIT_DIR",
        Path(settings.BASE_DIR) / ".private" / "otp-rate-limits",
    )
    directory = Path(configured).expanduser()
    absolute = directory.absolute()
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current = current / part
        if current.is_symlink():
            raise ImproperlyConfigured("OTP rate-limit directory path must not contain symlinks.")
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        directory = directory.resolve(strict=True)
        os.chmod(directory, 0o700)
    except OSError as exc:
        raise ImproperlyConfigured(
            "OTP rate-limit storage is unavailable; OTP sending is disabled."
        ) from exc
    if os.name != "posix" or not hasattr(fcntl, "flock"):
        raise ImproperlyConfigured(
            "This OTP rate-limit backend requires POSIX file locking."
        )
    return directory


def _open_private(path: Path, flags: int) -> int:
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags | nofollow, 0o600)
        os.fchmod(fd, 0o600)
        return fd
    except OSError as exc:
        raise ImproperlyConfigured(
            "OTP rate-limit storage is unavailable or unsafe."
        ) from exc


def _read_state(path: Path) -> dict:
    try:
        fd = _open_private(path, os.O_RDONLY)
    except ImproperlyConfigured as exc:
        # A missing state file is the only recoverable open failure.
        if isinstance(exc.__cause__, FileNotFoundError):
            return {"phone": {}, "ip": {}}
        raise
    try:
        with os.fdopen(fd, "r", encoding="utf-8") as handle:
            state = json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ImproperlyConfigured(
            "OTP rate-limit state is unreadable; OTP sending is disabled."
        ) from exc
    if not isinstance(state, dict) or any(
        not isinstance(state.get(scope, {}), dict) for scope in ("phone", "ip")
    ):
        raise ImproperlyConfigured(
            "OTP rate-limit state is invalid; OTP sending is disabled."
        )
    state.setdefault("phone", {})
    state.setdefault("ip", {})
    return state


def _write_state(path: Path, state: dict) -> None:
    fd = -1
    temp_name = None
    try:
        fd, temp_name = tempfile.mkstemp(prefix=".otp-rate-", dir=str(path.parent))
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            fd = -1
            json.dump(state, handle, separators=(",", ":"), sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
        temp_name = None
        directory_fd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except OSError as exc:
        raise ImproperlyConfigured(
            "OTP rate-limit state could not be saved; OTP sending is disabled."
        ) from exc
    finally:
        if fd >= 0:
            os.close(fd)
        if temp_name is not None:
            try:
                os.unlink(temp_name)
            except FileNotFoundError:
                pass


def claim_otp_send(phone: str, ip_address: str | None = None) -> None:
    """Atomically claim a send slot for the phone and, when available, the IP.

    Limits: at most five sends per rolling hour and at least sixty seconds
    between sends for either identity. All Passenger workers on this host
    share the same locked state file.
    """
    identities = [("phone", _identity_digest("phone", phone))]
    if ip_address:
        identities.append(("ip", _identity_digest("ip", ip_address)))

    directory = _private_directory()
    lock_path = directory / "otp-send-rate-limit.lock"
    state_path = directory / "otp-send-rate-limit.json"
    lock_fd = _open_private(lock_path, os.O_CREAT | os.O_RDWR)

    try:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX)
        except OSError as exc:
            raise ImproperlyConfigured(
                "OTP rate-limit locking is unavailable; OTP sending is disabled."
            ) from exc

        state = _read_state(state_path)
        now = time.time()
        cutoff = now - WINDOW_SECONDS

        # Prune expired entries before evaluating the current identities.
        for scope in ("phone", "ip"):
            entries = state[scope]
            for digest, timestamps in list(entries.items()):
                if not isinstance(timestamps, list):
                    raise ImproperlyConfigured(
                        "OTP rate-limit state is invalid; OTP sending is disabled."
                    )
                recent = []
                for timestamp in timestamps:
                    if not isinstance(timestamp, (int, float)):
                        raise ImproperlyConfigured(
                            "OTP rate-limit state is invalid; OTP sending is disabled."
                        )
                    if timestamp > cutoff:
                        recent.append(float(timestamp))
                if recent:
                    entries[digest] = recent
                else:
                    entries.pop(digest, None)

        for scope, digest in identities:
            recent = state[scope].get(digest, [])
            if len(recent) >= MAX_SENDS_PER_WINDOW:
                raise RateLimitExceeded
            if recent and now - max(recent) < COOLDOWN_SECONDS:
                raise RateLimitExceeded

        for scope, digest in identities:
            state[scope].setdefault(digest, []).append(now)

        tracked = len(state["phone"]) + len(state["ip"])
        if tracked > MAX_TRACKED_IDENTITIES:
            raise ImproperlyConfigured(
                "OTP rate-limit storage reached its safety limit; OTP sending is disabled."
            )

        _write_state(state_path, state)
    except (RateLimitExceeded, ImproperlyConfigured):
        raise
    except OSError as exc:
        raise ImproperlyConfigured(
            "OTP rate-limit storage is unavailable; OTP sending is disabled."
        ) from exc
    finally:
        # Closing the descriptor releases the advisory lock even on exceptions.
        os.close(lock_fd)

