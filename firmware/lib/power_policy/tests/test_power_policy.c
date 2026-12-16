/* Host-side tests for the transmit power policy. Build and run with run.sh. */

#include "../power_policy.h"

#include <stdio.h>

static int failures;

#define CHECK(cond)                                                                                \
	do {                                                                                       \
		if (!(cond)) {                                                                     \
			printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);                     \
			failures++;                                                                \
		}                                                                                  \
	} while (0)

#define MARGIN 10
#define HOLD   3

/* Run slots against a Neko that hears the node down to `weakest` dBm. */
static int run(struct power_policy *p, int slots, int weakest)
{
	int misses = 0;

	for (int i = 0; i < slots; i++) {
		const bool answered = power_policy_slot_dbm(p) >= weakest;

		misses += !answered;
		power_policy_slot_done(p, answered);
	}

	return misses;
}

static void test_starts_at_full_power(void)
{
	struct power_policy p;

	power_policy_init(&p, MARGIN, HOLD);
	CHECK(power_policy_slot_dbm(&p) == 8);
	CHECK(power_policy_report_dbm(&p) == 8);
	CHECK(power_policy_full_dbm() == 8);
}

static void test_steps_down_to_the_floor(void)
{
	struct power_policy p;

	power_policy_init(&p, MARGIN, HOLD);
	power_policy_slot_done(&p, true);
	CHECK(power_policy_slot_dbm(&p) == 7);
	CHECK(power_policy_report_dbm(&p) == 8);
	CHECK(run(&p, 50, -100) == 0);
	CHECK(power_policy_slot_dbm(&p) == -20);
	CHECK(power_policy_report_dbm(&p) == -8);
}

/* Reports keep the margin, or full power if that is not enough. */
static void test_margin_always_kept(void)
{
	struct power_policy p;

	power_policy_init(&p, MARGIN, HOLD);
	for (int i = 0; i < 20; i++) {
		const int report = power_policy_report_dbm(&p);

		CHECK(report == 8 || report - power_policy_slot_dbm(&p) >= MARGIN);
		power_policy_slot_done(&p, true);
	}
}

static void test_one_miss_goes_up_and_holds(void)
{
	struct power_policy p;

	power_policy_init(&p, MARGIN, HOLD);
	run(&p, 9, -100);
	CHECK(power_policy_slot_dbm(&p) == -8);
	power_policy_slot_done(&p, false);
	CHECK(power_policy_slot_dbm(&p) == -4);
	run(&p, HOLD, -100);
	CHECK(power_policy_slot_dbm(&p) == -4);
	power_policy_slot_done(&p, true);
	CHECK(power_policy_slot_dbm(&p) == -8);
}

static void test_two_misses_go_to_full_power(void)
{
	struct power_policy p;

	power_policy_init(&p, MARGIN, HOLD);
	run(&p, 50, -100);
	power_policy_slot_done(&p, false);
	power_policy_slot_done(&p, false);
	CHECK(power_policy_slot_dbm(&p) == 8);
	CHECK(power_policy_report_dbm(&p) == 8);
}

/* A Neko that never answers leaves the node at full power. */
static void test_never_answered(void)
{
	struct power_policy p;

	power_policy_init(&p, MARGIN, HOLD);
	for (int i = 0; i < 300; i++) {
		power_policy_slot_done(&p, false);
		CHECK(power_policy_report_dbm(&p) == 8);
	}
}

/* On any steady path, reports settle where Neko hears them. */
static void test_settles_above_the_limit(void)
{
	for (int weakest = -24; weakest <= 8; weakest++) {
		struct power_policy p;
		int misses;

		power_policy_init(&p, MARGIN, 15);
		run(&p, 100, weakest);
		misses = 0;
		for (int i = 0; i < 1000; i++) {
			CHECK(power_policy_report_dbm(&p) >= weakest);
			misses += run(&p, 1, weakest);
		}
		CHECK(misses <= 1000 / 16);
	}
}

int main(void)
{
	test_starts_at_full_power();
	test_steps_down_to_the_floor();
	test_margin_always_kept();
	test_one_miss_goes_up_and_holds();
	test_two_misses_go_to_full_power();
	test_never_answered();
	test_settles_above_the_limit();

	if (failures) {
		printf("%d check(s) failed\n", failures);
		return 1;
	}
	printf("power_policy: all tests passed\n");
	return 0;
}
