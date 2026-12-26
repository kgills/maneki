import base64
import json
import re
import shutil
import subprocess

import pytest

from neko import apns
from neko.apns import ApnsError, Client, Credentials, Result, der_to_raw, make_token

DEVICE = "ab" * 32
NOW = 1_800_000_000.0


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def test_der_to_raw_pads_and_strips():
    # r has a leading zero byte (its top bit is set); s is short.
    r = b"\x00" + b"\x80" + b"\x01" * 31
    s = b"\x02" * 30
    der = (
        bytes([0x30, 4 + len(r) + len(s), 0x02, len(r)]) + r + bytes([0x02, len(s)]) + s
    )
    raw = der_to_raw(der)
    assert raw == r[1:] + b"\x00\x00" + s


def test_der_to_raw_refuses_garbage():
    with pytest.raises(ValueError):
        der_to_raw(b"\x31\x06\x02\x01\x01\x02\x01\x01")


@pytest.mark.skipif(shutil.which("openssl") is None, reason="needs openssl")
def test_token_verifies_with_openssl(tmp_path):
    key = tmp_path / "key.p8"
    subprocess.run(
        ["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", key],
        check=True,
    )
    public = tmp_path / "public.pem"
    subprocess.run(
        ["openssl", "ec", "-in", key, "-pubout", "-out", public],
        check=True,
        capture_output=True,
    )
    creds = Credentials(key, "KEY123", "TEAM456", "com.example.app")

    token = make_token(creds, NOW)
    header, claims, signature = token.split(".")
    assert json.loads(unb64(header)) == {"alg": "ES256", "kid": "KEY123"}
    assert json.loads(unb64(claims)) == {"iss": "TEAM456", "iat": int(NOW)}
    raw = unb64(signature)
    assert len(raw) == 64

    # Back to DER, and let openssl check the signature.
    def integer(b: bytes) -> bytes:
        b = b.lstrip(b"\x00") or b"\x00"
        if b[0] & 0x80:
            b = b"\x00" + b
        return bytes([0x02, len(b)]) + b

    body = integer(raw[:32]) + integer(raw[32:])
    (tmp_path / "sig").write_bytes(bytes([0x30, len(body)]) + body)
    check = subprocess.run(
        [
            "openssl",
            "dgst",
            "-sha256",
            "-verify",
            public,
            "-signature",
            tmp_path / "sig",
        ],
        input=f"{header}.{claims}".encode(),
        capture_output=True,
    )
    assert check.returncode == 0, check.stdout + check.stderr


class FakeRun:
    """Stands in for openssl and curl."""

    def __init__(self, answers=None):
        self.calls = []
        self.answers = list(answers or [(b"", 200)])

    def __call__(self, args, input=None, **kwargs):
        self.calls.append((args, input))
        if args[0] == "openssl":
            der = bytes([0x30, 6, 0x02, 1, 1, 0x02, 1, 2])
            return subprocess.CompletedProcess(args, 0, der, b"")
        body, code = self.answers.pop(0) if self.answers else (b"", 200)
        return subprocess.CompletedProcess(
            args, 0, body + b"\n" + str(code).encode(), b""
        )

    def curl_configs(self):
        return [i.decode() for a, i in self.calls if a[0] == "curl"]


@pytest.fixture
def creds(tmp_path):
    return Credentials(tmp_path / "key.p8", "KEY123", "TEAM456", "com.example.app")


def test_send_puts_the_token_on_stdin_not_the_command_line(creds):
    run = FakeRun()
    client = Client(creds, run=run, clock=lambda: NOW)
    payload = apns.alert_payload('Desk "office"', "27.5 °C\\n", thread="desk")
    assert client.send(DEVICE, "production", payload) == Result(200)
    ((args, stdin),) = [(a, i) for a, i in run.calls if a[0] == "curl"]
    assert "--http2" in args and not any("bearer" in a for a in args)
    config = stdin.decode()
    assert f'url = "https://api.push.apple.com/3/device/{DEVICE}"' in config
    assert 'header = "authorization: bearer ' in config
    assert 'header = "apns-topic: com.example.app"' in config
    # The payload survives curl's quoting.
    data = config.split("data-raw = ", 1)[1].strip()
    unquoted = re.sub(r"\\(.)", lambda m: m.group(1), data[1:-1])
    assert json.loads(unquoted) == payload


def test_sandbox_host(creds):
    run = FakeRun()
    Client(creds, run=run, clock=lambda: NOW).send(DEVICE, "sandbox", {})
    assert "api.sandbox.push.apple.com" in run.curl_configs()[0]


def test_token_kept_then_renewed(creds):
    now = [NOW]
    run = FakeRun()
    client = Client(creds, run=run, clock=lambda: now[0])
    client.send(DEVICE, "production", {})
    now[0] += 49 * 60
    client.send(DEVICE, "production", {})
    assert sum(1 for a, _ in run.calls if a[0] == "openssl") == 1
    now[0] += 2 * 60
    client.send(DEVICE, "production", {})
    assert sum(1 for a, _ in run.calls if a[0] == "openssl") == 2


def test_refusals(creds):
    run = FakeRun(
        [
            (b'{"reason":"Unregistered"}', 410),
            (b'{"reason":"BadDeviceToken"}', 400),
            (b'{"reason":"PayloadTooLarge"}', 413),
            (b'{"reason":"ExpiredProviderToken"}', 403),
        ]
    )
    client = Client(creds, run=run, clock=lambda: NOW)
    results = [client.send(DEVICE, "production", {}) for _ in range(4)]
    assert [r.gone for r in results] == [True, True, False, False]
    assert results[2].reason == "PayloadTooLarge" and not results[2].ok
    # After an expired token, the next send signs a new one.
    client.send(DEVICE, "production", {})
    assert sum(1 for a, _ in run.calls if a[0] == "openssl") == 2


@pytest.mark.parametrize(
    "device, environment",
    [("XYZ", "production"), ("", "production"), (DEVICE, "staging")],
)
def test_send_refuses_bad_input(creds, device, environment):
    with pytest.raises(ApnsError):
        Client(creds, run=FakeRun()).send(device, environment, {})


def test_curl_failure_is_an_error(creds):
    def run(args, input=None, **kwargs):
        if args[0] == "openssl":
            return FakeRun()(args, input)
        return subprocess.CompletedProcess(
            args, 6, b"", b"curl: (6) Could not resolve host"
        )

    with pytest.raises(ApnsError, match="resolve"):
        Client(creds, run=run).send(DEVICE, "production", {})
