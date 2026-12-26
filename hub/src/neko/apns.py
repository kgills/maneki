"""Send notifications through Apple's push service (APNs) to the iPhone app.

Apple needs HTTP/2 and a token signed with ES256. Python's standard library
has neither, so this uses two programs Raspberry Pi OS already has: openssl
to sign, and curl (built with HTTP/2) to send. That keeps the Pi Zero 2 W's
memory free of an HTTP/2 client and a crypto library.

The key is an APNs authentication key (.p8) made in the Apple developer
account, with its Key ID and the Team ID. The signed token is valid for an
hour; Apple refuses one renewed more often than every 20 minutes, so it is
kept for 50. Neither the key nor the token is ever logged, and the token is
given to curl on its standard input, not its command line, where any user
on the Pi could read it.
"""

from __future__ import annotations

import base64
import json
import logging
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("neko.apns")

HOSTS = {
    "production": "https://api.push.apple.com",
    "sandbox": "https://api.sandbox.push.apple.com",
}
TOKEN_LIFE_S = 50 * 60
TIMEOUT_S = 30
# Answers that mean the device token is no use any more (the app was
# removed, or the token belongs to the other environment).
GONE = {"BadDeviceToken", "Unregistered", "DeviceTokenNotForTopic"}


class ApnsError(Exception):
    """The notification could not be handed to Apple at all."""


@dataclass(frozen=True)
class Credentials:
    key: Path  # the .p8 file
    key_id: str
    team_id: str
    topic: str  # the app's bundle ID


@dataclass(frozen=True)
class Result:
    status: int  # HTTP status from Apple; 200 is accepted
    reason: str | None = None  # Apple's reason, when refused

    @property
    def ok(self) -> bool:
        return self.status == 200

    @property
    def gone(self) -> bool:
        """The device token should be forgotten."""
        return self.status == 410 or (self.status == 400 and self.reason in GONE)


Run = Callable[..., subprocess.CompletedProcess]


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def der_to_raw(der: bytes, size: int = 32) -> bytes:
    """An ECDSA signature from openssl (DER) as JWT wants it: r then s."""

    def integer(at: int) -> tuple[int, int]:
        if der[at] != 0x02:
            raise ValueError("not an integer")
        length = der[at + 1]
        start = at + 2
        return int.from_bytes(der[start : start + length], "big"), start + length

    if len(der) < 8 or der[0] != 0x30:
        raise ValueError("not a DER signature")
    # A P-256 signature is short enough that its length is one byte.
    r, after_r = integer(2)
    s, _ = integer(after_r)
    return r.to_bytes(size, "big") + s.to_bytes(size, "big")


def sign(key: Path, data: bytes, run: Run = subprocess.run) -> bytes:
    try:
        done = run(
            ["openssl", "dgst", "-sha256", "-sign", str(key)],
            input=data,
            capture_output=True,
            timeout=TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ApnsError(f"openssl: {e}") from e
    if done.returncode != 0:
        # openssl's message names the file, not its contents.
        raise ApnsError(f"openssl could not sign: {done.stderr.decode().strip()}")
    try:
        return der_to_raw(done.stdout)
    except (ValueError, IndexError) as e:
        raise ApnsError(f"openssl gave an unexpected signature: {e}") from e


def make_token(creds: Credentials, now: float, run: Run = subprocess.run) -> str:
    header = b64url(json.dumps({"alg": "ES256", "kid": creds.key_id}).encode())
    claims = b64url(json.dumps({"iss": creds.team_id, "iat": int(now)}).encode())
    signing_input = f"{header}.{claims}".encode()
    return f"{header}.{claims}.{b64url(sign(creds.key, signing_input, run))}"


def curl_quote(text: str) -> str:
    """text as a double-quoted string in a curl config file."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return '"' + escaped.replace("\n", "\\n").replace("\r", "\\r") + '"'


def alert_payload(title: str, body: str, thread: str | None = None, **extra) -> dict:
    aps: dict = {"alert": {"title": title, "body": body}, "sound": "default"}
    if thread:
        aps["thread-id"] = thread  # groups a node's notifications on the phone
    return {"aps": aps, **extra}


class Client:
    def __init__(
        self,
        creds: Credentials,
        run: Run = subprocess.run,
        clock: Callable[[], float] = time.time,
    ):
        self.creds = creds
        self._run = run
        self._clock = clock
        self._token: str | None = None
        self._token_time = 0.0

    def token(self) -> str:
        now = self._clock()
        if self._token is None or now - self._token_time >= TOKEN_LIFE_S:
            self._token = make_token(self.creds, now, self._run)
            self._token_time = now
        return self._token

    def send(self, device: str, environment: str, payload: dict) -> Result:
        if environment not in HOSTS:
            raise ApnsError(f"unknown environment {environment!r}")
        if not device or not all(c in "0123456789abcdef" for c in device):
            raise ApnsError("device token is not hexadecimal")
        config = "\n".join(
            [
                f"url = {curl_quote(f'{HOSTS[environment]}/3/device/{device}')}",
                f"header = {curl_quote('authorization: bearer ' + self.token())}",
                f"header = {curl_quote('apns-topic: ' + self.creds.topic)}",
                'header = "apns-push-type: alert"',
                'header = "apns-priority: 10"',
                'header = "content-type: application/json"',
                f"data-raw = {curl_quote(json.dumps(payload))}",
                "",
            ]
        )
        try:
            done = self._run(
                [
                    "curl",
                    "--http2",
                    "--silent",
                    "--show-error",
                    "--max-time",
                    str(TIMEOUT_S),
                    "--write-out",
                    "\n%{http_code}",
                    "--config",
                    "-",
                ],
                input=config.encode(),
                capture_output=True,
                timeout=TIMEOUT_S + 5,
            )
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ApnsError(f"curl: {e}") from e
        if done.returncode != 0:
            raise ApnsError(f"curl: {done.stderr.decode().strip() or done.returncode}")
        body, _, code = done.stdout.decode().rpartition("\n")
        try:
            status = int(code)
        except ValueError:
            raise ApnsError(f"curl gave no status: {code!r}") from None
        reason = None
        if body.strip():
            try:
                reason = json.loads(body).get("reason")
            except (ValueError, AttributeError):
                reason = body.strip()[:200]
        if status == 403 and reason in {
            "ExpiredProviderToken",
            "InvalidProviderToken",
        }:
            self._token = None  # make a new one next time
        return Result(status, reason)
