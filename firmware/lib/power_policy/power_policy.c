#include "power_policy.h"

/* The nRF52840's power levels in dBm, strongest first. -40 is left out. */
static const int8_t levels[] = {8, 7, 6, 5, 4, 3, 2, 0, -4, -8, -12, -16, -20};

#define LEVEL_COUNT (sizeof(levels) / sizeof(levels[0]))

/* How far a slot goes back up after one miss. */
#define MISS_STEP_DB 4

/* The weakest level of at least `dbm`, or full power if none is. */
static uint8_t level_for(int dbm)
{
	uint8_t level = 0;

	for (uint8_t i = 0; i < LEVEL_COUNT; i++) {
		if (levels[i] >= dbm) {
			level = i;
		}
	}

	return level;
}

void power_policy_init(struct power_policy *policy, uint8_t margin_db, uint8_t hold_slots)
{
	*policy = (struct power_policy){
		.margin_db = margin_db,
		.hold_slots = hold_slots,
	};
}

int8_t power_policy_full_dbm(void)
{
	return levels[0];
}

int8_t power_policy_slot_dbm(const struct power_policy *policy)
{
	return levels[policy->slot_level];
}

int8_t power_policy_report_dbm(const struct power_policy *policy)
{
	return levels[level_for(levels[policy->slot_level] + policy->margin_db)];
}

void power_policy_slot_done(struct power_policy *policy, bool answered)
{
	if (!answered) {
		policy->slot_level =
			policy->missed ? 0 : level_for(levels[policy->slot_level] + MISS_STEP_DB);
		policy->missed = true;
		policy->hold = policy->hold_slots;
		return;
	}

	policy->missed = false;
	if (policy->hold > 0) {
		policy->hold--;
	} else if (policy->slot_level < LEVEL_COUNT - 1) {
		policy->slot_level++;
	}
}
