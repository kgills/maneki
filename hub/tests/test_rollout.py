import contextlib
import hashlib
import json
import struct
from types import SimpleNamespace

import pytest

from neko import rollout, update
from neko.rollout import (
    Node,
    Release,
    choose_release,
    command_rollout,
    fetch_asset,
    fetch_image,
    load_nodes,
    plan,
)
from neko.update import ALREADY, UPDATED, Slots, UpdateError

TAG = "fw-v1.2.0"
DESK = "E6:F2:F5:CF:46:18"
LAMP = "C0:11:22:33:44:55"
HALL = "D0:11:22:33:44:66"

NODES = f"""
[[node]]
address = "{HALL}"
name = "hall"
variant = "slot"

[[node]]
address = "{DESK.lower()}"
name = "desk"
variant = "slot"
test = true

[[node]]
address = "{LAMP}"
variant = "lamp"
"""


def make_image(sha=bytes(range(32)), version=(1, 2, 0)):
    header = struct.pack("<IIHHII", 0x96F3B83D, 0, 0x200, 0, 16, 0)
    header += struct.pack("<BBHI", *version, 0)
    tlvs = struct.pack("<HH", 0x10, 32) + sha
    info = struct.pack("<HH", 0x6907, 4 + len(tlvs)) + tlvs
    return header.ljust(0x200, b"\0") + b"\xaa" * 16 + info


SLOT_IMAGE = make_image(bytes([1]) * 32)
LAMP_IMAGE = make_image(bytes([2]) * 32)
PLAIN_IMAGE = make_image(bytes([3]) * 32)

MANIFEST = {
    "tag": TAG,
    "version": "1.2.0",
    "commit": "abc",
    "variants": {
        "plain": {"bin": "p.bin", "image_sha256": "03" * 32, "slot_every": None},
        "slot": {"bin": "s.bin", "image_sha256": "01" * 32, "slot_every": 4},
        "lamp": {"bin": "l.bin", "image_sha256": "02" * 32, "slot_every": 1},
    },
}


def release_json(tag=TAG, prerelease=False, draft=False, digests=True):
    files = {
        "manifest.json": json.dumps(MANIFEST).encode(),
        "s.bin": SLOT_IMAGE,
        "l.bin": LAMP_IMAGE,
        "p.bin": PLAIN_IMAGE,
    }
    assets = [
        {
            "name": name,
            "browser_download_url": f"https://dl/{tag}/{name}",
            "digest": "sha256:" + hashlib.sha256(data).hexdigest() if digests else None,
        }
        for name, data in files.items()
    ]
    return {"tag_name": tag, "prerelease": prerelease, "draft": draft, "assets": assets}


def fake_get(releases):
    files = {
        f"https://dl/{TAG}/manifest.json": json.dumps(MANIFEST).encode(),
        f"https://dl/{TAG}/s.bin": SLOT_IMAGE,
        f"https://dl/{TAG}/l.bin": LAMP_IMAGE,
        f"https://dl/{TAG}/p.bin": PLAIN_IMAGE,
    }
    fetched = []

    def get(url, accept="application/octet-stream"):
        fetched.append(url)
        if url.startswith(rollout.API):
            return json.dumps(releases).encode()
        return files[url]

    get.fetched = fetched
    return get


# --- Node list ----------------------------------------------------------------


def test_load_nodes():
    nodes = load_nodes(NODES)
    assert nodes[1] == Node(DESK, "slot", "desk", True)
    assert nodes[2] == Node(LAMP, "lamp", "", False)
    assert nodes[1].label == f"desk ({DESK})"
    assert nodes[2].label == LAMP


def test_load_nodes_empty():
    assert load_nodes("") == []


@pytest.mark.parametrize(
    "text, message",
    [
        ("[[node]]\nvariant = 'slot'\n", "address missing"),
        (f"[[node]]\naddress = '{DESK}'\n", "variant"),
        (f"[[node]]\naddress = '{DESK}'\nvariant = 'Slot'\n", "variant"),
        (f"[[node]]\naddress = '{DESK}'\nvariant = 'slot'\ntest = 1\n", "true or"),
        (f"[[node]]\naddress = '{DESK}'\nvariant = 'slot'\ncolour = 1\n", "colour"),
        ("[[node]]\naddress = 'E6:F2'\nvariant = 'slot'\n", "not a Bluetooth"),
        (
            f"[[node]]\naddress = '{DESK}'\nvariant = 'slot'\n" * 2,
            "listed twice",
        ),
        ("[nodes]\n", "unknown nodes"),
        ("node = 1\n", "write each node"),
        ("[[node]\n", "node list"),
    ],
)
def test_load_nodes_refuses(text, message):
    with pytest.raises(UpdateError, match=message):
        load_nodes(text)


# --- Releases -----------------------------------------------------------------


def test_choose_release_newest_firmware():
    releases = [
        release_json("hub-v0.2.0"),
        release_json("fw-v1.3.0", draft=True),
        release_json("fw-v1.2.0", prerelease=True),
        release_json("fw-v1.1.0"),
    ]
    chosen = choose_release(releases, None)
    assert (chosen.tag, chosen.prerelease) == ("fw-v1.2.0", True)
    assert choose_release(releases, "fw-v1.1.0").tag == "fw-v1.1.0"


def test_choose_release_refuses():
    with pytest.raises(UpdateError, match="no firmware release yet"):
        choose_release([release_json("hw-carrier-v0.1")], None)
    with pytest.raises(UpdateError, match="no firmware release fw-v9"):
        choose_release([release_json()], "fw-v9")


def test_fetch_asset_checks_digest():
    release = rollout.parse_release(release_json())
    get = fake_get([])
    assert fetch_asset(release, "s.bin", get) == SLOT_IMAGE
    bad = Release(TAG, False, {"s.bin": rollout.Asset("https://dl/x", "sha256:00")})
    with pytest.raises(UpdateError, match="damaged"):
        fetch_asset(bad, "s.bin", lambda url, accept=None: SLOT_IMAGE)
    with pytest.raises(UpdateError, match="has no"):
        fetch_asset(release, "missing.bin", get)


def test_fetch_asset_without_digest():
    release = rollout.parse_release(release_json(digests=False))
    assert fetch_asset(release, "l.bin", fake_get([])) == LAMP_IMAGE


def test_fetch_image_checks_manifest_hash():
    release = rollout.parse_release(release_json(digests=False))
    variant = dict(MANIFEST["variants"]["slot"], bin="l.bin")
    with pytest.raises(UpdateError, match="not the image the manifest names"):
        fetch_image(release, variant, fake_get([]))


# --- Plan ---------------------------------------------------------------------


def nodes_plus_plain():
    return [
        *load_nodes(NODES),
        Node("A0:00:00:00:00:01", "plain"),
        Node(HALL[:-1] + "7", "x"),
    ]


def test_plan_release_goes_to_all_test_first():
    release = Release(TAG, False, {})
    steps = plan(nodes_plus_plain(), release, MANIFEST)
    assert steps[0].node.address == DESK
    sent = [s.node.address for s in steps if s.variant]
    assert sent == [DESK, HALL, LAMP]
    reasons = {s.node.variant: s.reason for s in steps if not s.variant}
    assert reasons == {
        "plain": "no connection slot: update over USB",
        "x": "no x build in this release",
    }


def test_plan_prerelease_goes_to_test_nodes_only():
    release = Release(TAG, True, {})
    steps = plan(nodes_plus_plain(), release, MANIFEST)
    assert [s.node.address for s in steps if s.variant] == [DESK]
    assert all(
        s.reason == "pre-release: test nodes only" for s in steps if not s.node.test
    )


def test_plan_refuses_other_manifest():
    with pytest.raises(UpdateError, match="manifest is for"):
        plan([], Release("fw-v9.9.9", False, {}), MANIFEST)


# --- The command --------------------------------------------------------------


def args_for(tmp_path, tag=None, dry_run=False):
    nodes = tmp_path / "nodes.toml"
    nodes.write_text(NODES)
    return SimpleNamespace(
        nodes=nodes,
        repo="owner/repo",
        tag=tag,
        dry_run=dry_run,
        listener="neko-listener",
        tries=2,
        allow_downgrade=False,
    )


@contextlib.contextmanager
def no_watcher(address):
    yield address


def test_rollout_dry_run_sends_nothing(tmp_path, capsys):
    get = fake_get([release_json()])
    sent = []
    code = command_rollout(
        args_for(tmp_path, dry_run=True),
        no_watcher,
        get,
        lambda *a, **k: sent.append(a),
    )
    assert code == 0 and sent == []
    out = capsys.readouterr().out
    assert f"{TAG} (release)" in out
    assert f"desk ({DESK}): test node, slot: send s.bin" in out
    assert not any(url.endswith(".bin") for url in get.fetched)


def test_rollout_sends_each_node_its_variant(tmp_path, capsys):
    calls = []

    def send(watcher, address, data, slots, allow_downgrade):
        calls.append((watcher, address, data, slots))
        return ALREADY if address == DESK else UPDATED

    code = command_rollout(
        args_for(tmp_path), no_watcher, fake_get([release_json()]), send
    )
    assert code == 0
    assert [(c[1], c[2], c[3].every) for c in calls] == [
        (DESK, SLOT_IMAGE, 4),
        (HALL, SLOT_IMAGE, 4),
        (LAMP, LAMP_IMAGE, 1),
    ]
    assert calls[0][3] == Slots(4, "neko-listener", 2)
    assert calls[0][0] == DESK  # each node gets its own watcher
    out = capsys.readouterr().out
    assert f"desk ({DESK}): already runs it" in out
    assert f"{TAG}: 3 node(s) running it" in out


def test_rollout_prerelease_only_test_nodes(tmp_path):
    calls = []
    code = command_rollout(
        args_for(tmp_path),
        no_watcher,
        fake_get([release_json(prerelease=True)]),
        lambda w, address, *a, **k: calls.append(address) or UPDATED,
    )
    assert code == 0 and calls == [DESK]


def test_rollout_stops_at_first_failure(tmp_path, capsys):
    calls = []

    def send(watcher, address, *a, **k):
        calls.append(address)
        raise UpdateError("the update did not take: old image runs")

    code = command_rollout(
        args_for(tmp_path), no_watcher, fake_get([release_json()]), send
    )
    assert code == 1 and calls == [DESK]
    err = capsys.readouterr().err
    assert "FAILED" in err
    assert f"not tried: hall ({HALL}), {LAMP}" in err


# --- send_image ----------------------------------------------------------------


def image_state(sha, **flags):
    return SimpleNamespace(slot=0, version="1.2.0", hash=sha, **flags)


class Watcher:
    def __init__(self):
        self.forgotten = 0

    def forget(self):
        self.forgotten += 1


@pytest.fixture
def instant_slots(monkeypatch):
    monkeypatch.setattr(update, "wait_for_slot", lambda watcher, every: None)
    monkeypatch.setattr(
        update, "listener_paused", lambda service: contextlib.nullcontext()
    )


def test_send_image_updates_and_checks(instant_slots):
    old = image_state(bytes(32), active=True, confirmed=True)
    new = image_state(bytes([1]) * 32, active=True, confirmed=True)
    watcher = Watcher()
    result = update.send_image(
        watcher,
        DESK,
        SLOT_IMAGE,
        Slots(),
        images_read=lambda a: [new],
        sender=lambda *a: [old],
    )
    assert result == UPDATED and watcher.forgotten == 1


def test_send_image_already(instant_slots):
    running = image_state(bytes([1]) * 32, active=True, confirmed=True)
    result = update.send_image(
        Watcher(), DESK, SLOT_IMAGE, Slots(), sender=lambda *a: [running]
    )
    assert result == ALREADY


@pytest.mark.parametrize(
    "after, message",
    [
        (image_state(bytes(32), active=True, confirmed=True), "did not take"),
        (image_state(bytes([1]) * 32, active=True), "not confirmed"),
    ],
)
def test_send_image_fails(instant_slots, after, message):
    old = image_state(bytes(32), active=True, confirmed=True)
    with pytest.raises(UpdateError, match=message):
        update.send_image(
            Watcher(),
            DESK,
            SLOT_IMAGE,
            Slots(),
            images_read=lambda a: [after],
            sender=lambda *a: [old],
        )


def test_send_image_retries_then_gives_up(instant_slots):
    tries = []

    def sender(*a):
        tries.append(1)
        raise TimeoutError("no connection")

    with pytest.raises(UpdateError, match="no connection in 3 slots"):
        update.send_image(Watcher(), DESK, SLOT_IMAGE, Slots(tries=3), sender=sender)
    assert len(tries) == 3


def test_check_not_older():
    update.check_not_older("1.2.0+5", "1.2.0")
    update.check_not_older("1.1.9", "1.2.0")
    with pytest.raises(UpdateError, match="newer than 1.2.0"):
        update.check_not_older("1.3.0", "1.2.0")
    with pytest.raises(UpdateError, match="not a version"):
        update.check_not_older("x", "1.2.0")


def test_main_rollout_dry_run_needs_no_root(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(update.os, "geteuid", lambda: 1000)
    monkeypatch.setattr(rollout, "http_get", fake_get([release_json()]))
    nodes = tmp_path / "nodes.toml"
    nodes.write_text(NODES)
    assert update.main(["rollout", "--dry-run", "--nodes", str(nodes)]) == 0
    assert f"{TAG} (release)" in capsys.readouterr().out


def test_main_rollout_needs_root(monkeypatch, capsys):
    monkeypatch.setattr(update.os, "geteuid", lambda: 1000)
    assert update.main(["rollout"]) == 1
    assert "sudo" in capsys.readouterr().err


def test_load_nodes_temperature_limits():
    (node,) = load_nodes(
        '[[node]]\naddress = "E6:F2:F5:CF:46:18"\nvariant = "slot"\n'
        "temperature_min = 15\ntemperature_max = 27.5\n"
    )
    assert (node.temperature_min, node.temperature_max) == (15.0, 27.5)
    (plain,) = load_nodes('[[node]]\naddress = "E6:F2:F5:CF:46:18"\nvariant = "slot"\n')
    assert (plain.temperature_min, plain.temperature_max) == (None, None)


@pytest.mark.parametrize(
    "limits",
    [
        'temperature_min = "cold"',
        "temperature_max = true",
        "temperature_min = 20\ntemperature_max = 20",
    ],
)
def test_load_nodes_bad_temperature_limits(limits):
    with pytest.raises(UpdateError, match="temperature"):
        load_nodes(
            f'[[node]]\naddress = "E6:F2:F5:CF:46:18"\nvariant = "slot"\n{limits}\n'
        )
