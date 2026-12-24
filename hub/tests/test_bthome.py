import pytest

from neko.bthome import (
    DecodeError,
    decode_advertisement,
    decode_service_data,
    find_service_data,
)

# The example advertisement in docs/protocol.md.
DOC_EXAMPLE = bytes.fromhex("020106 1016D2FC40 0009 024709 0C930F F2000100")


def test_protocol_doc_example():
    report = decode_advertisement(DOC_EXAMPLE)
    assert report.values == {
        "packet_id": 9,
        "temperature_c": 23.75,
        "voltage_v": 3.987,
        "firmware": "0.1.0",
    }
    assert report.packet_id == 9
    assert report.unknown_object is None
    assert not report.trigger_based


def test_received_from_a_real_whisker():
    # Heard by the listener from firmware 0.1.0 on 2026-12-09.
    adv = bytes.fromhex("0201061016d2fc40000102b1080c1711f2000100")
    assert decode_advertisement(adv).values == {
        "packet_id": 1,
        "temperature_c": 22.25,
        "voltage_v": 4.375,
        "firmware": "0.1.0",
    }


def test_negative_temperature():
    report = decode_service_data(bytes.fromhex("40 02 18FC"))  # -1000 counts
    assert report.values["temperature_c"] == -10.0


def test_all_listed_objects():
    data = bytes.fromhex("40 0007 0164 02E803 03A00F 0CE40C 1101 1501 2001 2200")
    assert decode_service_data(data).values == {
        "packet_id": 7,
        "battery_pct": 100,
        "temperature_c": 10.0,
        "humidity_pct": 40.0,
        "voltage_v": 3.3,
        "opening": 1,
        "battery_low": 1,
        "moisture": 1,
        "moving": 0,
    }


def test_power_control_objects():
    # transmit power +8 dBm, scan request heard at -67 dBm, then the version
    report = decode_service_data(bytes.fromhex("40 0003 5908 59BD F2000100"))
    assert report.values == {
        "packet_id": 3,
        "tx_power_dbm": 8,
        "heard_rssi_dbm": -67,
        "firmware": "0.1.0",
    }
    assert report.unknown_object is None


def test_power_control_without_a_scan_request():
    report = decode_service_data(bytes.fromhex("40 0003 59FC F2000100"))
    assert report.values["tx_power_dbm"] == -4
    assert "heard_rssi_dbm" not in report.values


def test_a_third_count_is_not_understood():
    report = decode_service_data(bytes.fromhex("40 5908 59BD 5901"))
    assert report.unknown_object == 0x59


def test_unknown_object_stops_parsing():
    # 0x2F is not in the protocol; the voltage after it cannot be found.
    report = decode_service_data(bytes.fromhex("40 0003 2F01 0CE40C"))
    assert report.values == {"packet_id": 3}
    assert report.unknown_object == 0x2F


def test_trigger_based_flag():
    assert decode_service_data(bytes.fromhex("44 0001")).trigger_based


@pytest.mark.parametrize(
    "data, message",
    [
        (b"", "empty"),
        (bytes.fromhex("20 0001"), "version 1"),
        (bytes.fromhex("41 0001"), "encrypted"),
        (bytes.fromhex("40 0201"), "truncated object 0x02"),
        (bytes.fromhex("40 F20001"), "truncated firmware"),
    ],
)
def test_decode_errors(data, message):
    with pytest.raises(DecodeError, match=message):
        decode_service_data(data)


def test_advertisement_without_bthome():
    # Flags and a 16-bit service UUID list only.
    assert decode_advertisement(bytes.fromhex("020106 03030FFE")) is None


def test_other_service_data_is_ignored():
    adv = bytes.fromhex("020106 0416AAFE00")
    assert find_service_data(adv) is None


def test_malformed_ad_length_does_not_raise():
    # The second structure claims 0x20 bytes but the data ends.
    assert find_service_data(bytes.fromhex("020106 2016D2FC40")) is None
