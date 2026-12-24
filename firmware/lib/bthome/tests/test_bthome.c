/* Host-side tests for the BTHome encoder. Build and run with run.sh. */

#include "../bthome.h"

#include <errno.h>
#include <stdio.h>
#include <string.h>

static int failures;

#define CHECK(cond)                                                                                \
	do {                                                                                       \
		if (!(cond)) {                                                                     \
			printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);                     \
			failures++;                                                                \
		}                                                                                  \
	} while (0)

#define CHECK_BYTES(buf, ...)                                                                      \
	do {                                                                                       \
		const uint8_t expect[] = {__VA_ARGS__};                                            \
		CHECK(bthome_len(buf) == sizeof(expect));                                          \
		CHECK(memcmp((buf)->data, expect, sizeof(expect)) == 0);                           \
	} while (0)

/* The example from the BTHome format page: 25.00 C and 50.55 %. */
static void test_spec_example(void)
{
	uint8_t storage[BTHOME_MAX_SERVICE_DATA_LEN];
	struct bthome_buf b;

	CHECK(bthome_init(&b, storage, sizeof(storage), false) == 0);
	CHECK(bthome_add_temperature(&b, 2500) == 0);
	CHECK(bthome_add_humidity(&b, 5055) == 0);
	CHECK_BYTES(&b, 0xD2, 0xFC, 0x40, 0x02, 0xC4, 0x09, 0x03, 0xBF, 0x13);
}

/* The worked example in docs/protocol.md. */
static void test_protocol_doc_example(void)
{
	uint8_t storage[BTHOME_MAX_SERVICE_DATA_LEN];
	struct bthome_buf b;

	CHECK(bthome_init(&b, storage, sizeof(storage), false) == 0);
	CHECK(bthome_add_packet_id(&b, 9) == 0);
	CHECK(bthome_add_temperature(&b, 2375) == 0);
	CHECK(bthome_add_voltage(&b, 3987) == 0);
	CHECK(bthome_add_firmware_version(&b, 0, 1, 0) == 0);
	CHECK_BYTES(&b, 0xD2, 0xFC, 0x40, 0x00, 0x09, 0x02, 0x47, 0x09, 0x0C, 0x93, 0x0F, 0xF2,
		    0x00, 0x01, 0x00);
}

static void test_header(void)
{
	uint8_t storage[BTHOME_MAX_SERVICE_DATA_LEN];
	struct bthome_buf b;

	CHECK(bthome_init(&b, storage, sizeof(storage), false) == 0);
	CHECK_BYTES(&b, 0xD2, 0xFC, 0x40);
	CHECK(bthome_init(&b, storage, sizeof(storage), true) == 0);
	CHECK_BYTES(&b, 0xD2, 0xFC, 0x44);
	CHECK(bthome_init(&b, storage, 2, false) == -ENOMEM);
}

static void test_each_object(void)
{
	uint8_t storage[BTHOME_MAX_SERVICE_DATA_LEN];
	struct bthome_buf b;

	CHECK(bthome_init(&b, storage, sizeof(storage), false) == 0);
	CHECK(bthome_add_packet_id(&b, 9) == 0);
	CHECK(bthome_add_battery(&b, 97) == 0);
	CHECK(bthome_add_temperature(&b, -1850) == 0); /* -18.50 C = 0xF8C6 */
	CHECK(bthome_add_humidity(&b, 0) == 0);
	CHECK(bthome_add_voltage(&b, 3987) == 0); /* 0x0F93 */
	CHECK(bthome_add_binary(&b, BTHOME_ID_MOISTURE, true) == 0);
	CHECK(bthome_add_firmware_version(&b, 6, 1, 0) == 0); /* spec example: F2 00 01 06 */
	CHECK_BYTES(&b, 0xD2, 0xFC, 0x40, 0x00, 0x09, 0x01, 0x61, 0x02, 0xC6, 0xF8, 0x03, 0x00,
		    0x00, 0x0C, 0x93, 0x0F, 0x20, 0x01, 0xF2, 0x00, 0x01, 0x06);
}

static void test_binary_ids(void)
{
	uint8_t storage[BTHOME_MAX_SERVICE_DATA_LEN];
	struct bthome_buf b;

	CHECK(bthome_init(&b, storage, sizeof(storage), true) == 0);
	CHECK(bthome_add_binary(&b, BTHOME_ID_OPENING, true) == 0);
	CHECK(bthome_add_binary(&b, BTHOME_ID_BATTERY_LOW, false) == 0);
	CHECK(bthome_add_binary(&b, BTHOME_ID_MOVING, true) == 0);
	CHECK_BYTES(&b, 0xD2, 0xFC, 0x44, 0x11, 0x01, 0x15, 0x00, 0x22, 0x01);
	/* a numeric object id is not a binary sensor */
	CHECK(bthome_add_binary(&b, BTHOME_ID_FIRMWARE_VERSION, true) == -EINVAL);
}

static void test_order_is_enforced(void)
{
	uint8_t storage[BTHOME_MAX_SERVICE_DATA_LEN];
	struct bthome_buf b;

	CHECK(bthome_init(&b, storage, sizeof(storage), false) == 0);
	CHECK(bthome_add_voltage(&b, 3000) == 0);
	CHECK(bthome_add_temperature(&b, 2000) == -EINVAL);
	/* the rejected object left nothing behind, and a repeat of the same id is allowed */
	CHECK_BYTES(&b, 0xD2, 0xFC, 0x40, 0x0C, 0xB8, 0x0B);
	CHECK(bthome_add_voltage(&b, 3001) == 0);
	CHECK(bthome_len(&b) == 9);
}

static void test_count_int8(void)
{
	uint8_t storage[BTHOME_MAX_SERVICE_DATA_LEN];
	struct bthome_buf b;

	CHECK(bthome_init(&b, storage, sizeof(storage), false) == 0);
	CHECK(bthome_add_count_int8(&b, 8) == 0);
	CHECK(bthome_add_count_int8(&b, -67) == 0);
	CHECK_BYTES(&b, 0xD2, 0xFC, 0x40, 0x59, 0x08, 0x59, 0xBD);
}

static void test_capacity(void)
{
	uint8_t storage[BTHOME_HEADER_LEN + 4];
	struct bthome_buf b;

	CHECK(bthome_init(&b, storage, sizeof(storage), false) == 0);
	CHECK(bthome_add_packet_id(&b, 1) == 0);           /* 2 bytes: fits */
	CHECK(bthome_add_temperature(&b, 100) == -ENOMEM); /* 3 bytes: does not */
	CHECK(bthome_len(&b) == BTHOME_HEADER_LEN + 2);
	CHECK(bthome_add_battery(&b, 50) == 0); /* 2 bytes: exactly fills */
	CHECK(bthome_len(&b) == sizeof(storage));
	CHECK(bthome_add_binary(&b, BTHOME_ID_MOISTURE, false) == -ENOMEM);
}

int main(void)
{
	test_spec_example();
	test_protocol_doc_example();
	test_header();
	test_each_object();
	test_binary_ids();
	test_order_is_enforced();
	test_count_int8();
	test_capacity();

	if (failures) {
		printf("%d check(s) failed\n", failures);
		return 1;
	}
	printf("bthome: all tests passed\n");
	return 0;
}
