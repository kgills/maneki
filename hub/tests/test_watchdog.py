import pytest

from neko.watchdog import (
    Action,
    Policy,
    Watchdog,
    default_gateway,
    read_last_reboot,
    write_last_reboot,
)

ROUTES = """\
Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT
wlan0\t0001A8C0\t00000000\t0001\t0\t0\t600\t00FFFFFF\t0\t0\t0
wlan0\t00000000\t0101A8C0\t0003\t0\t0\t600\t00000000\t0\t0\t0
tailscale0\t00000064\t00000000\t0001\t0\t0\t0\t000000FF\t0\t0\t0
"""

POLICY = Policy(
    reconnect_after=3, reboot_after=10, min_uptime_s=900, reboot_every_s=3600
)
NOW = 1_800_000_000.0
UP = 7200.0  # long enough after boot


def run(watchdog: Watchdog, results: list[bool], uptime_s: float = UP) -> list:
    return [
        watchdog.step(ok, NOW + 60 * i, uptime_s + 60 * i)
        for i, ok in enumerate(results)
    ]


def test_default_gateway():
    assert default_gateway(ROUTES) == "192.168.1.1"


def test_default_gateway_none_without_default_route():
    no_default = "\n".join(
        line for line in ROUTES.splitlines() if "\t00000000\t0101" not in line
    )
    assert default_gateway(no_default) is None
    assert default_gateway("") is None


def test_healthy_network_does_nothing():
    assert set(run(Watchdog(POLICY), [True] * 30)) == {Action.NONE}


def test_reconnects_every_few_failures_then_reboots():
    actions = run(Watchdog(POLICY), [False] * 10)
    assert [i + 1 for i, a in enumerate(actions) if a is Action.RECONNECT] == [
        3,
        6,
        9,
    ]
    assert actions[-1] is Action.REBOOT


def test_success_starts_the_count_again():
    watchdog = Watchdog(POLICY)
    actions = run(watchdog, [False] * 8 + [True] + [False] * 8)
    assert Action.REBOOT not in actions
    assert watchdog.failures == 8


def test_no_reboot_soon_after_boot():
    watchdog = Watchdog(POLICY)
    actions = run(watchdog, [False] * 12, uptime_s=60)
    assert actions[9] is Action.NONE  # 10th failure: uptime 600 s < 900 s
    assert actions[11] is Action.RECONNECT  # still reconnects on the cadence
    assert Action.REBOOT not in actions
    # Once the Pi has been up long enough, the next failure reboots.
    assert watchdog.step(False, NOW, 1000) is Action.REBOOT


def test_at_most_one_reboot_per_interval():
    recent = Watchdog(POLICY, last_reboot=NOW - 1800)
    assert Action.REBOOT not in run(recent, [False] * 20)
    old = Watchdog(POLICY, last_reboot=NOW - 4000)
    assert run(old, [False] * 10)[-1] is Action.REBOOT


def test_last_reboot_in_the_future_does_not_block():
    watchdog = Watchdog(POLICY, last_reboot=NOW + 86400)
    assert run(watchdog, [False] * 10)[-1] is Action.REBOOT


def test_no_reboot_policy_only_reconnects():
    policy = Policy(reboot=False)
    actions = run(Watchdog(policy), [False] * 30)
    assert Action.REBOOT not in actions
    assert actions.count(Action.RECONNECT) == 10


@pytest.mark.parametrize("text", ["", "garbage", None])
def test_last_reboot_file(tmp_path, text):
    path = tmp_path / "state" / "last-reboot"
    if text is not None:
        path.parent.mkdir()
        path.write_text(text)
    assert read_last_reboot(path) is None
    write_last_reboot(path, NOW)
    assert read_last_reboot(path) == NOW
