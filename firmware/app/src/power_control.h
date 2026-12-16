#ifndef WHISKER_POWER_CONTROL_H_
#define WHISKER_POWER_CONTROL_H_

#include <stdbool.h>

#include <zephyr/kernel.h>

/*
 * Transmit power control (docs/downlink.md). In a slot, every fourth report,
 * the node checks that Neko's scanner answers, and sets its own transmit power
 * from that.
 */

/*
 * Call once, after Bluetooth is enabled. Power control stays off if no Neko
 * address is set or this fails.
 */
int power_control_init(void);

enum power_control_burst {
	POWER_CONTROL_REPORT, /* an ordinary report */
	POWER_CONTROL_SLOT,   /* weaker, to test what Neko still hears */
	POWER_CONTROL_RESEND, /* a slot's report again, at full power */
};

/*
 * Call before each burst is built: gives the controller the power for this
 * kind of burst, and clears the readings of the last slot.
 */
int power_control_apply(enum power_control_burst burst);

/*
 * Call in place of the burst delay in a slot. Returns when Neko has sent
 * enough scan requests or connected, or after the timeout, and
 * updates the power level. False if the report should be sent again at
 * full power, because Neko did not hear it.
 */
bool power_control_slot(k_timeout_t timeout);

/*
 * True if power control is on: a Neko address is set. Slots are then
 * advertised so that the controller answers that address only.
 */
bool power_control_active(void);

/* The transmit power of the burst last applied, in dBm. */
int8_t power_control_tx_power(void);

/*
 * How strongly Neko's scan request arrived in the last slot, in dBm. False
 * if Neko sent none in that slot, or no slot has passed yet.
 */
bool power_control_heard(int8_t *rssi);

#endif /* WHISKER_POWER_CONTROL_H_ */
