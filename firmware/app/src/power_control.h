#ifndef WHISKER_POWER_CONTROL_H_
#define WHISKER_POWER_CONTROL_H_

#include <stdbool.h>

#include <zephyr/kernel.h>

/*
 * Transmit power control prototype (docs/downlink.md). In a connection slot
 * the node measures how strongly it hears Neko's scan request, and sets its
 * own transmit power from that.
 */

/* Call once, after Bluetooth is enabled. */
int power_control_init(void);

/* Call before each burst: gives the controller the current power level. */
int power_control_apply(void);

/*
 * Call in place of the burst delay in a connection slot. Returns when Neko
 * has sent a scan request or connected, or after the timeout, and updates
 * the power level. True if Neko was heard.
 */
bool power_control_slot(k_timeout_t timeout);

/* The transmit power the next burst is sent at, in dBm. */
int8_t power_control_tx_power(void);

/*
 * How strongly Neko's scan request arrived in the last slot, in dBm. False
 * if Neko sent none in that slot, or no slot has passed yet.
 */
bool power_control_heard(int8_t *rssi);

#endif /* WHISKER_POWER_CONTROL_H_ */
