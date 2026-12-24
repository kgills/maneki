import io
import json
import signal

import pytest

from neko import listener
from neko.hci import Advertisement
from neko.listener import Deduplicator, run

ADDRESS = "E6:F2:F5:CF:46:18"


def bthome_adv(packet_id, rssi=-40, address=ADDRESS):
    data = bytes.fromhex(f"0201060916d2fc4000{packet_id:02x}0c1711")
    return Advertisement(address, True, rssi, data)


def test_deduplicator():
    d = Deduplicator(window_s=30)
    assert d.is_new(ADDRESS, 5, now=0.0)
    assert not d.is_new(ADDRESS, 5, now=1.0)  # repeat within the burst
    assert d.is_new(ADDRESS, 6, now=60.0)  # next report
    assert d.is_new("AA:BB:CC:DD:EE:FF", 6, now=60.0)  # another node
    # The same id long after (counter wrapped, reports missed) is new.
    assert d.is_new(ADDRESS, 6, now=200.0)


def test_run_prints_each_report_once():
    advs = [
        bthome_adv(1, rssi=-40),
        bthome_adv(1, rssi=-45),  # repeat in the same burst
        Advertisement("11:22:33:44:55:66", False, -70, bytes.fromhex("020106")),
        bthome_adv(2, rssi=-42),
    ]
    out = io.StringIO()
    assert run(iter(advs), Deduplicator(), out) == 2

    lines = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [(r["packet_id"], r["rssi"]) for r in lines] == [(1, -40), (2, -42)]
    assert lines[0]["address"] == ADDRESS
    assert lines[0]["voltage_v"] == 4.375
    assert lines[0]["raw"] == advs[0].data.hex()
    assert lines[0]["time"].endswith("+00:00")


def test_run_publishes_each_report_once():
    published = []
    advs = [bthome_adv(1), bthome_adv(1), bthome_adv(2)]
    run(iter(advs), Deduplicator(), io.StringIO(), publish=published.append)
    assert [r["packet_id"] for r in published] == [1, 2]
    assert published[0]["address"] == ADDRESS


def test_run_counts_reports_when_stopped():
    def scanner():
        yield bthome_adv(1)
        yield bthome_adv(2)
        raise KeyboardInterrupt  # what Ctrl-C or SIGTERM looks like

    assert run(scanner(), Deduplicator(), io.StringIO()) == 2


def test_sigterm_handler_stops_like_ctrl_c():
    with pytest.raises(KeyboardInterrupt):
        listener._stop_on_sigterm(signal.SIGTERM, None)


def test_run_skips_undecodable_bthome():
    encrypted = Advertisement(ADDRESS, True, -40, bytes.fromhex("0516d2fc410001"))
    out = io.StringIO()
    assert run(iter([encrypted, encrypted]), Deduplicator(), out) == 0
    assert out.getvalue() == ""
