/*
 * BTHome v2 service data encoder.
 *
 * Builds the service data element of a BTHome v2 advertisement: the 16-bit
 * UUID 0xFCD2, the device information byte, then a list of objects. See
 * https://bthome.io/format/ and docs/protocol.md.
 *
 * The code has no dependencies beyond the C library, so it also builds and
 * is tested on a PC.
 */

#ifndef WHISKER_BTHOME_H_
#define WHISKER_BTHOME_H_

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** 16-bit service data UUID assigned to BTHome. */
#define BTHOME_SERVICE_UUID 0xFCD2

/** Bytes written by bthome_init(): the UUID and the device information byte. */
#define BTHOME_HEADER_LEN 3

/**
 * Largest service data that fits in a legacy advertisement next to the
 * flags element: 31 - 3 (flags) - 2 (length and type of this element).
 */
#define BTHOME_MAX_SERVICE_DATA_LEN 26

/** Object ids used by Whisker. Objects must be added in ascending id order. */
enum bthome_object_id {
	BTHOME_ID_PACKET_ID = 0x00,
	BTHOME_ID_BATTERY = 0x01,
	BTHOME_ID_TEMPERATURE = 0x02,
	BTHOME_ID_HUMIDITY = 0x03,
	BTHOME_ID_VOLTAGE = 0x0C,
	BTHOME_ID_OPENING = 0x11,
	BTHOME_ID_BATTERY_LOW = 0x15,
	BTHOME_ID_MOISTURE = 0x20,
	BTHOME_ID_MOVING = 0x22,
	BTHOME_ID_COUNT_INT8 = 0x59,
	BTHOME_ID_FIRMWARE_VERSION = 0xF2,
};

/** Builder state. Treat the fields as private. */
struct bthome_buf {
	uint8_t *data;
	size_t cap;
	size_t len;
	int last_id;
};

/**
 * Start a payload in @p storage.
 *
 * @param trigger_based true for a device that advertises on events instead
 *                      of at a regular interval.
 * @return 0, or -ENOMEM if @p cap is smaller than BTHOME_HEADER_LEN.
 */
int bthome_init(struct bthome_buf *buf, uint8_t *storage, size_t cap, bool trigger_based);

/** Number of bytes of service data built so far. */
size_t bthome_len(const struct bthome_buf *buf);

/*
 * Each of these appends one object. They return 0 on success, -EINVAL if
 * the object id is lower than one already added (the format requires
 * ascending order), or -ENOMEM if the object does not fit. On failure the
 * payload is left unchanged.
 */

/** Packet counter, so a receiver can drop repeats of the same packet. */
int bthome_add_packet_id(struct bthome_buf *buf, uint8_t id);

/** Battery level in percent. */
int bthome_add_battery(struct bthome_buf *buf, uint8_t percent);

/** Temperature in hundredths of a degree Celsius. */
int bthome_add_temperature(struct bthome_buf *buf, int16_t centi_celsius);

/** Relative humidity in hundredths of a percent. */
int bthome_add_humidity(struct bthome_buf *buf, uint16_t centi_percent);

/** Voltage in millivolts. */
int bthome_add_voltage(struct bthome_buf *buf, uint16_t millivolts);

/** A binary sensor: one of the on/off object ids, such as BTHOME_ID_MOISTURE. */
int bthome_add_binary(struct bthome_buf *buf, enum bthome_object_id id, bool on);

/**
 * A signed count with no unit. Whisker uses it for radio figures in dBm
 * (docs/protocol.md); the order of repeats tells them apart.
 */
int bthome_add_count_int8(struct bthome_buf *buf, int8_t count);

/** Firmware version as major.minor.patch. */
int bthome_add_firmware_version(struct bthome_buf *buf, uint8_t major, uint8_t minor,
				uint8_t patch);

#ifdef __cplusplus
}
#endif

#endif /* WHISKER_BTHOME_H_ */
