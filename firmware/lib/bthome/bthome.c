#include "bthome.h"

#include <errno.h>
#include <string.h>

/* Device information byte: BTHome version 2 in bits 5-7, trigger flag in bit 2. */
#define DEVICE_INFO_V2      0x40
#define DEVICE_INFO_TRIGGER 0x04

int bthome_init(struct bthome_buf *buf, uint8_t *storage, size_t cap, bool trigger_based)
{
	if (cap < BTHOME_HEADER_LEN) {
		return -ENOMEM;
	}

	buf->data = storage;
	buf->cap = cap;
	buf->last_id = -1;

	storage[0] = BTHOME_SERVICE_UUID & 0xFF;
	storage[1] = BTHOME_SERVICE_UUID >> 8;
	storage[2] = DEVICE_INFO_V2 | (trigger_based ? DEVICE_INFO_TRIGGER : 0);
	buf->len = BTHOME_HEADER_LEN;

	return 0;
}

size_t bthome_len(const struct bthome_buf *buf)
{
	return buf->len;
}

static int add(struct bthome_buf *buf, enum bthome_object_id id, const uint8_t *value, size_t len)
{
	if ((int)id < buf->last_id) {
		return -EINVAL;
	}
	if (buf->len + 1 + len > buf->cap) {
		return -ENOMEM;
	}

	buf->data[buf->len++] = (uint8_t)id;
	memcpy(&buf->data[buf->len], value, len);
	buf->len += len;
	buf->last_id = id;

	return 0;
}

static int add_u16(struct bthome_buf *buf, enum bthome_object_id id, uint16_t value)
{
	const uint8_t le[] = {value & 0xFF, value >> 8};

	return add(buf, id, le, sizeof(le));
}

int bthome_add_packet_id(struct bthome_buf *buf, uint8_t id)
{
	return add(buf, BTHOME_ID_PACKET_ID, &id, 1);
}

int bthome_add_battery(struct bthome_buf *buf, uint8_t percent)
{
	return add(buf, BTHOME_ID_BATTERY, &percent, 1);
}

int bthome_add_temperature(struct bthome_buf *buf, int16_t centi_celsius)
{
	return add_u16(buf, BTHOME_ID_TEMPERATURE, (uint16_t)centi_celsius);
}

int bthome_add_humidity(struct bthome_buf *buf, uint16_t centi_percent)
{
	return add_u16(buf, BTHOME_ID_HUMIDITY, centi_percent);
}

int bthome_add_voltage(struct bthome_buf *buf, uint16_t millivolts)
{
	return add_u16(buf, BTHOME_ID_VOLTAGE, millivolts);
}

int bthome_add_binary(struct bthome_buf *buf, enum bthome_object_id id, bool on)
{
	const uint8_t value = on ? 1 : 0;

	switch (id) {
	case BTHOME_ID_OPENING:
	case BTHOME_ID_BATTERY_LOW:
	case BTHOME_ID_MOISTURE:
	case BTHOME_ID_MOVING:
		return add(buf, id, &value, 1);
	default:
		return -EINVAL;
	}
}

int bthome_add_count_int8(struct bthome_buf *buf, int8_t count)
{
	const uint8_t value = (uint8_t)count;

	return add(buf, BTHOME_ID_COUNT_INT8, &value, 1);
}

int bthome_add_firmware_version(struct bthome_buf *buf, uint8_t major, uint8_t minor, uint8_t patch)
{
	/* A 24-bit little-endian value whose bytes read back as major.minor.patch. */
	const uint8_t le[] = {patch, minor, major};

	return add(buf, BTHOME_ID_FIRMWARE_VERSION, le, sizeof(le));
}
