"""The phones that get notifications: their APNs device tokens.

The app registers its token through neko-api (POST /api/v1/devices) each
time it starts; neko-alert reads the list and forgets a token that Apple
says is no longer valid. Both run as the neko user and share one JSON file,
/var/lib/neko/devices.json. Every change takes a lock and replaces the file
whole, so neither sees the other's half-written file.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

DEVICES_FILE = Path("/var/lib/neko/devices.json")
ENVIRONMENTS = ("production", "sandbox")
TOKEN = re.compile(r"^[0-9a-f]{64,200}$")
MAX_DEVICES = 20
MAX_NAME = 60


class DeviceError(ValueError):
    """A registration that cannot be accepted."""


@dataclass(frozen=True)
class Device:
    token: str  # hexadecimal, as the app gives it
    environment: str  # production (TestFlight, App Store) or sandbox (Xcode)
    login: str  # the Tailscale login that registered it
    name: str  # the phone's name, for the log and the list
    registered: str  # ISO time of the last registration


def check(token: object, environment: object, name: object) -> tuple[str, str, str]:
    if not isinstance(token, str) or not TOKEN.match(token.lower()):
        raise DeviceError("token must be the device token in hexadecimal")
    if environment not in ENVIRONMENTS:
        raise DeviceError(f"environment must be one of {', '.join(ENVIRONMENTS)}")
    if name is None:
        name = ""
    if not isinstance(name, str):
        raise DeviceError("name must be text")
    return token.lower(), environment, name.strip()[:MAX_NAME]


class Devices:
    def __init__(self, path: Path = DEVICES_FILE):
        self.path = path

    @contextmanager
    def _locked(self) -> Iterator[None]:
        lock = self.path.with_name(self.path.name + ".lock")
        with open(lock, "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

    def _read(self) -> list[Device]:
        try:
            data = json.loads(self.path.read_text())
        except FileNotFoundError:
            return []
        except ValueError:
            return []  # a damaged file: start again; the apps re-register
        devices = []
        for entry in data if isinstance(data, list) else []:
            try:
                devices.append(Device(**entry))
            except TypeError:
                continue
        return devices

    def _write(self, devices: list[Device]) -> None:
        fd, temp = tempfile.mkstemp(dir=self.path.parent, prefix=".devices-")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump([asdict(d) for d in devices], f, indent=1)
                f.write("\n")
            os.replace(temp, self.path)
        except BaseException:
            os.unlink(temp)
            raise

    def all(self) -> list[Device]:
        with self._locked():
            return self._read()

    def register(self, device: Device) -> None:
        """Add a device, or refresh one already there."""
        with self._locked():
            others = [d for d in self._read() if d.token != device.token]
            # Newest last; the oldest go when there are too many.
            self._write((others + [device])[-MAX_DEVICES:])

    def forget(self, token: str) -> bool:
        with self._locked():
            devices = self._read()
            kept = [d for d in devices if d.token != token]
            if len(kept) == len(devices):
                return False
            self._write(kept)
            return True
