from datetime import datetime

from neko.clock import Clock


def test_stamp_says_whether_the_clock_is_set(tmp_path):
    boot_id = tmp_path / "boot_id"
    boot_id.write_text("553e082a\n")
    synced = tmp_path / "synchronized"
    clock = Clock(synced, boot_id)

    before = clock.stamp()
    assert before["clock_synced"] is False
    assert before["boot_id"] == "553e082a"
    assert datetime.fromisoformat(before["time"]).tzinfo is not None

    synced.touch()
    after = clock.stamp()
    assert after["clock_synced"] is True
    assert after["uptime_s"] >= before["uptime_s"]


def test_without_a_boot_id_there_is_only_the_time(tmp_path):
    assert list(Clock(tmp_path / "a", tmp_path / "b").stamp()) == ["time"]
