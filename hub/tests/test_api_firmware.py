import contextlib
import json

import pytest
from test_rollout import (
    DESK,
    HALL,
    LAMP,
    NODES,
    TAG,
    args_for,
    fake_get,
    release_json,
)

from neko import api_firmware
from neko.api import Api, State
from neko.api_firmware import Firmware, Releases, unit_active
from neko.rollout import (
    Progress,
    UpdateError,
    command_rollout,
    load_nodes,
    read_request,
)
from neko.update import UPDATED

ME = {"Tailscale-User-Login": "me@example.com", "X-Neko-Client": "test"}


def releases_json():
    newest = release_json(prerelease=True)
    newest.update(
        published_at="2026-12-24T20:40:00Z", html_url="https://x/r", body="- y"
    )
    return [release_json("hub-v0.2.0"), newest]


def make_firmware(tmp_path, active=False, releases=None):
    get = fake_get(releases if releases is not None else releases_json())
    return Firmware(
        Releases("owner/repo", get),
        lambda: load_nodes(NODES),
        lambda: {DESK: "0.0.9"},
        tmp_path / "rollout",
        active=lambda: active,
    )


# --- Releases -------------------------------------------------------------------


def test_releases_are_cached():
    calls = []
    get = fake_get(releases_json())

    def counting(url, accept="x"):
        calls.append(url)
        return get(url, accept)

    clock = [0.0]
    releases = Releases("o/r", counting, clock=lambda: clock[0])
    releases.releases()
    releases.releases()
    assert len(calls) == 1
    clock[0] = api_firmware.CACHE_S + 1
    releases.releases()
    assert len(calls) == 2


def test_overview(tmp_path):
    answer = make_firmware(tmp_path).overview()
    assert answer["error"] is None
    assert answer["releases"] == [
        {
            "tag": TAG,
            "prerelease": True,
            "published": "2026-12-24T20:40:00Z",
            "url": "https://x/r",
            "notes": "- y",
        }
    ]
    newest = answer["newest"]
    assert newest["tag"] == TAG and newest["prerelease"]
    desk = newest["nodes"][0]
    assert desk == {
        "address": DESK,
        "name": "desk",
        "variant": "slot",
        "test": True,
        "action": "send",
        "reason": None,
        "running": "0.0.9",
    }
    assert {n["address"]: n["action"] for n in newest["nodes"]} == {
        DESK: "send",
        HALL: "skip",
        LAMP: "skip",
    }
    assert answer["rollout"] is None


@pytest.mark.parametrize(
    "running, action, reason",
    [
        ("1.1.0", "send", None),
        ("1.2.0", "current", "already runs 1.2.0"),
        ("1.2.0+3", "current", "already runs 1.2.0+3"),
        ("1.3.0", "skip", "runs a newer version, 1.3.0"),
        ("odd", "send", None),
        (None, "send", None),
    ],
)
def test_plan_compares_the_running_version(tmp_path, running, action, reason):
    firmware = make_firmware(tmp_path)
    firmware.running = lambda: {DESK: running} if running else {}
    desk = firmware.overview()["newest"]["nodes"][0]
    assert (desk["action"], desk["reason"], desk["running"]) == (
        action,
        reason,
        running,
    )


def test_overview_when_github_fails(tmp_path):
    def broken(url, accept="x"):
        raise OSError("no network")

    firmware = make_firmware(tmp_path)
    firmware.releases.get = broken
    answer = firmware.overview()
    assert answer["releases"] == [] and "no network" in answer["error"]


def test_overview_no_firmware_release(tmp_path):
    answer = make_firmware(
        tmp_path, releases=[release_json("hw-carrier-v0.1")]
    ).overview()
    assert answer["releases"] == [] and answer["newest"] is None


# --- Requests and progress ------------------------------------------------------


def test_request_writes_the_file(tmp_path):
    firmware = make_firmware(tmp_path)
    status, answer = firmware.request(json.dumps({"tag": TAG}).encode(), "me@x")
    assert (status, answer) == (202, {"state": "requested", "tag": TAG})
    request = json.loads(firmware.request_file.read_text())
    assert request["tag"] == TAG and request["requested_by"] == "me@x"
    assert firmware.rollout() == {"state": "requested", "tag": TAG, "nodes": []}
    status, answer = firmware.request(json.dumps({"tag": TAG}).encode(), "me@x")
    assert status == 409


@pytest.mark.parametrize(
    "body, status",
    [
        (b"not json", 400),
        (b"[1]", 400),
        (b'{"tag": "../../etc"}', 400),
        (b'{"tag": "fw-v9.9.9"}', 404),
    ],
)
def test_request_refused(tmp_path, body, status):
    firmware = make_firmware(tmp_path)
    assert firmware.request(body, "me@x")[0] == status
    assert not firmware.request_file.exists()


def test_rollout_status_states(tmp_path):
    firmware = make_firmware(tmp_path, active=True)
    firmware.dir.mkdir()
    firmware.status_file.write_text(json.dumps({"state": "running", "tag": TAG}))
    assert firmware.rollout()["state"] == "running"
    assert firmware.request(json.dumps({"tag": TAG}).encode(), "me")[0] == 409
    firmware.active = lambda: False
    assert firmware.rollout()["state"] == "interrupted"
    # An interrupted rollout does not block a new one.
    assert firmware.request(json.dumps({"tag": TAG}).encode(), "me")[0] == 202
    firmware.request_file.unlink()
    firmware.status_file.write_text("{")
    assert firmware.rollout()["state"] == "unknown"


def test_unit_active():
    import subprocess

    def run(answer):
        return lambda cmd, **k: subprocess.CompletedProcess(cmd, 0, answer + "\n", "")

    assert unit_active(run("active"))
    assert not unit_active(run("inactive"))

    def missing(cmd, **kwargs):
        raise FileNotFoundError

    assert not unit_active(missing)


def test_read_request(tmp_path):
    path = tmp_path / "request.json"
    path.write_text(json.dumps({"tag": TAG, "requested_by": "me@x", "requested": "t"}))
    assert read_request(path) == (TAG, "me@x")
    assert not path.exists()


@pytest.mark.parametrize(
    "text",
    [
        "nope",
        "[]",
        json.dumps({"tag": "fw-v1; rm -rf /"}),
        json.dumps({"tag": TAG, "command": "x"}),
        json.dumps({"tag": TAG, "requested_by": 1}),
    ],
)
def test_read_request_refuses(tmp_path, text):
    path = tmp_path / "request.json"
    path.write_text(text)
    with pytest.raises(UpdateError):
        read_request(path)
    assert not path.exists()


def test_progress_file(tmp_path):
    path = tmp_path / "status.json"
    progress = Progress(path, "me@x")
    assert json.loads(path.read_text())["state"] == "running"
    progress.finish("broke")
    status = json.loads(path.read_text())
    assert status["state"] == "failed" and status["error"] == "broke"
    assert status["requested_by"] == "me@x" and status["finished"]
    assert path.stat().st_mode & 0o777 == 0o644


@contextlib.contextmanager
def no_watcher(address):
    yield address


def test_rollout_from_a_request_writes_progress(tmp_path):
    rollout_dir = tmp_path / "rollout"
    rollout_dir.mkdir()
    request = rollout_dir / "request.json"
    request.write_text(json.dumps({"tag": TAG, "requested_by": "me@x"}))
    args = args_for(tmp_path)
    args.request = request
    args.status_file = rollout_dir / "status.json"
    seen = []

    def send(watcher, address, *a, **k):
        seen.append(json.loads(args.status_file.read_text()))
        return UPDATED

    get = fake_get([release_json(prerelease=True)])
    assert command_rollout(args, no_watcher, get, send) == 0
    assert not request.exists()
    assert [n["state"] for n in seen[0]["nodes"]] == ["working", "skipped", "skipped"]
    status = json.loads(args.status_file.read_text())
    assert status["state"] == "done" and status["tag"] == TAG
    assert status["requested_by"] == "me@x"
    assert status["nodes"][0] == {
        "address": DESK,
        "name": "desk",
        "variant": "slot",
        "test": True,
        "state": "updated",
        "detail": None,
    }
    assert status["nodes"][1]["detail"] == "pre-release: test nodes only"


def test_rollout_failure_is_in_the_status(tmp_path):
    args = args_for(tmp_path)
    args.status_file = tmp_path / "status.json"

    def send(*a, **k):
        raise UpdateError("the update did not take")

    get = fake_get([release_json()])
    assert command_rollout(args, no_watcher, get, send) == 1
    status = json.loads(args.status_file.read_text())
    assert status["state"] == "failed" and "did not take" in status["error"]
    assert status["nodes"][0]["state"] == "failed"
    assert status["nodes"][1]["state"] == "waiting"


def test_rollout_bad_request_is_in_the_status(tmp_path):
    args = args_for(tmp_path)
    args.request = tmp_path / "request.json"
    args.request.write_text("{}")
    args.status_file = tmp_path / "status.json"
    with pytest.raises(UpdateError):
        command_rollout(args, no_watcher, fake_get([]), None)
    status = json.loads(args.status_file.read_text())
    assert status["state"] == "failed" and "tag" in status["error"]


# --- Through the API ------------------------------------------------------------


def make_api(tmp_path):
    a = Api(State(), {"me@example.com"}, None, backup=lambda: None)
    a.firmware = make_firmware(tmp_path)
    return a


def test_api_firmware_endpoints(tmp_path):
    a = make_api(tmp_path)
    status, answer = a.handle("/api/v1/firmware", ME)
    assert status == 200 and answer["newest"]["tag"] == TAG
    assert a.handle("/api/v1/rollout", ME) == (200, None)


def test_api_post_rollout(tmp_path):
    a = make_api(tmp_path)
    body = json.dumps({"tag": TAG}).encode()
    without = {"Tailscale-User-Login": "me@example.com"}
    status, answer = a.handle_post("/api/v1/rollout", without, body)
    assert status == 403 and "X-Neko-Client" in answer["error"]
    assert a.handle_post("/api/v1/rollout", {"X-Neko-Client": "x"}, body)[0] == 401
    assert a.handle_post("/api/v1/rollout", ME, body)[0] == 202
    assert a.handle("/api/v1/rollout", ME)[1]["state"] == "requested"
    assert a.handle_post("/api/v1/nodes", ME, body)[0] == 404


def test_api_post_through_http(tmp_path):
    import threading
    import urllib.error
    import urllib.request

    from neko import api

    server = api.serve(make_api(tmp_path), "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/api/v1/rollout"
    try:
        body = json.dumps({"tag": TAG}).encode()
        request = urllib.request.Request(url, data=body, headers=ME, method="POST")
        with urllib.request.urlopen(request, timeout=5) as response:
            assert response.status == 202
        big = urllib.request.Request(url, data=b"x" * 5000, headers=ME, method="POST")
        with pytest.raises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(big, timeout=5)
        assert error.value.code == 413
    finally:
        server.shutdown()
        server.server_close()
