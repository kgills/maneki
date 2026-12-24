#ifndef POWER_POLICY_H_
#define POWER_POLICY_H_

#include <stdbool.h>
#include <stdint.h>

/*
 * Chooses a node's transmit power from whether Neko answered.
 *
 * Every few reports one is a slot, sent weaker than the others by a margin.
 * An answer proves that Neko hears the node at that power, so the other
 * reports have at least the margin to spare. The slot then goes one level
 * weaker. Without an answer it goes back up, and tries a weaker level again
 * only after a number of answered slots.
 */

struct power_policy {
	uint8_t margin_db;  /* how much weaker a slot is than a report */
	uint8_t hold_slots; /* answered slots before trying weaker again */

	/* Private. */
	uint8_t slot_level;
	uint8_t hold;
	bool missed;
};

/** Start at full power. */
void power_policy_init(struct power_policy *policy, uint8_t margin_db, uint8_t hold_slots);

/** Full power, in dBm. */
int8_t power_policy_full_dbm(void);

/** The power to send the next slot at, in dBm. */
int8_t power_policy_slot_dbm(const struct power_policy *policy);

/** The power to send ordinary reports at, in dBm. */
int8_t power_policy_report_dbm(const struct power_policy *policy);

/** Call after each slot. A second miss in a row goes back to full power. */
void power_policy_slot_done(struct power_policy *policy, bool answered);

#endif /* POWER_POLICY_H_ */
