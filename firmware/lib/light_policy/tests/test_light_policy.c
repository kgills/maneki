/* Host-side tests for the lamp policy. Build and run with run.sh. */

#include "../light_policy.h"

#include <stdio.h>

static int failures;

#define CHECK(cond)                                                                                \
	do {                                                                                       \
		if (!(cond)) {                                                                     \
			printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);                     \
			failures++;                                                                \
		}                                                                                  \
	} while (0)

#define ON_TIME 60000

static struct light_policy p;
static struct light_inputs in;
static struct light_outputs out;

static void start(enum light_mode mode, bool motion)
{
	light_policy_init(&p, ON_TIME, 0, LIGHT_COLOUR_WARM);
	in = (struct light_inputs){.mode = mode, .motion = motion, .dark = true};
	light_policy_update(&p, &in, 0, &out);
}

static void at(int64_t now_ms)
{
	light_policy_update(&p, &in, now_ms, &out);
}

static bool lit(void)
{
	return out.warm_percent > 0 || out.white_percent > 0;
}

/* Press and release a button. */
static void press(bool *button, int64_t now_ms)
{
	*button = true;
	at(now_ms);
	*button = false;
	at(now_ms + 100);
}

static void test_off_and_on_modes(void)
{
	start(LIGHT_MODE_OFF, false);
	CHECK(!lit());
	in.motion = true;
	at(100);
	CHECK(!lit());

	in.mode = LIGHT_MODE_ON;
	at(200);
	CHECK(lit());
	CHECK(!out.timer);
	in.dark = false;
	in.motion = false;
	at(10 * ON_TIME);
	CHECK(lit());

	in.mode = LIGHT_MODE_OFF;
	at(10 * ON_TIME + 100);
	CHECK(!lit());
}

static void test_motion_lights_when_dark(void)
{
	start(LIGHT_MODE_MOTION, false);
	CHECK(!lit());

	in.motion = true;
	at(1000);
	CHECK(lit());
	CHECK(!out.timer);

	/* Lit for as long as the movement lasts, however long. */
	at(1000 + 5 * ON_TIME);
	CHECK(lit());

	in.motion = false;
	at(400000);
	CHECK(lit());
	CHECK(out.timer);
	CHECK(out.timer_at_ms == 400000 + ON_TIME);

	at(400000 + ON_TIME - 1);
	CHECK(lit());
	at(400000 + ON_TIME);
	CHECK(!lit());
	CHECK(!out.timer);
}

static void test_motion_ignored_in_daylight(void)
{
	start(LIGHT_MODE_MOTION, false);
	in.dark = false;
	in.motion = true;
	at(1000);
	CHECK(!lit());

	/* Getting dark while the movement goes on does not light it. */
	in.dark = true;
	at(2000);
	CHECK(!lit());

	in.motion = false;
	at(3000);
	in.motion = true;
	at(4000);
	CHECK(lit());
}

static void test_new_motion_restarts_the_timer(void)
{
	start(LIGHT_MODE_MOTION, false);
	in.motion = true;
	at(1000);
	in.motion = false;
	at(5000);

	/* The LEDs light the sensor, so "dark" is false: it must not matter. */
	in.dark = false;
	in.motion = true;
	at(50000);
	CHECK(lit());
	at(5000 + ON_TIME);
	CHECK(lit());
	in.motion = false;
	at(90000);
	CHECK(out.timer_at_ms == 90000 + ON_TIME);
	at(90000 + ON_TIME);
	CHECK(!lit());
}

static void test_motion_active_at_start_is_ignored(void)
{
	start(LIGHT_MODE_MOTION, true);
	CHECK(!lit());
	at(120000);
	CHECK(!lit());

	in.motion = false;
	at(130000);
	in.motion = true;
	at(140000);
	CHECK(lit());
}

static void test_switching_from_on_to_motion_times_out(void)
{
	start(LIGHT_MODE_ON, false);
	in.dark = false;
	in.mode = LIGHT_MODE_MOTION;
	at(1000);
	CHECK(lit());
	CHECK(out.timer);
	CHECK(out.timer_at_ms == 1000 + ON_TIME);
	at(1000 + ON_TIME);
	CHECK(!lit());

	/* From off, it waits for motion. */
	start(LIGHT_MODE_OFF, false);
	in.mode = LIGHT_MODE_MOTION;
	at(1000);
	CHECK(!lit());
}

static void test_brightness_button(void)
{
	static const uint8_t expected[] = {15, 35, 65, 100, 5};

	start(LIGHT_MODE_ON, false);
	CHECK(out.warm_percent == 5);
	CHECK(out.white_percent == 0);

	for (int i = 0; i < 5; i++) {
		in.brightness = true;
		at(1000 * (i + 1));
		CHECK(out.warm_percent == expected[i]);
		CHECK(out.save);
		/* Holding the button is one press. */
		at(1000 * (i + 1) + 300);
		CHECK(out.warm_percent == expected[i]);
		CHECK(!out.save);
		in.brightness = false;
		at(1000 * (i + 1) + 500);
		CHECK(!out.save);
	}
}

static void test_colour_button(void)
{
	start(LIGHT_MODE_ON, false);

	press(&in.colour, 1000);
	CHECK(out.warm_percent == 5 && out.white_percent == 5);
	CHECK(p.colour == LIGHT_COLOUR_BOTH);
	press(&in.colour, 2000);
	CHECK(out.warm_percent == 0 && out.white_percent == 5);
	press(&in.colour, 3000);
	CHECK(out.warm_percent == 5 && out.white_percent == 0);
}

static void test_buttons_ignored_while_off(void)
{
	start(LIGHT_MODE_OFF, false);
	press(&in.brightness, 1000);
	press(&in.colour, 2000);
	CHECK(p.level == 0);
	CHECK(p.colour == LIGHT_COLOUR_WARM);

	/* A button held while the lamp is switched on is not a press. */
	in.brightness = true;
	at(3000);
	in.mode = LIGHT_MODE_ON;
	at(4000);
	CHECK(p.level == 0);

	/* Nor is one held at power-up. */
	light_policy_init(&p, ON_TIME, 0, LIGHT_COLOUR_WARM);
	in = (struct light_inputs){.mode = LIGHT_MODE_ON, .brightness = true};
	light_policy_update(&p, &in, 0, &out);
	CHECK(p.level == 0);
}

static void test_saved_settings(void)
{
	light_policy_init(&p, ON_TIME, 3, LIGHT_COLOUR_WHITE);
	in = (struct light_inputs){.mode = LIGHT_MODE_ON};
	light_policy_update(&p, &in, 0, &out);
	CHECK(out.warm_percent == 0);
	CHECK(out.white_percent == 65);

	/* Values that were never saved, or were damaged. */
	light_policy_init(&p, ON_TIME, 200, 200);
	light_policy_update(&p, &in, 0, &out);
	CHECK(out.warm_percent == 5);
	CHECK(out.white_percent == 0);
}

int main(void)
{
	test_off_and_on_modes();
	test_motion_lights_when_dark();
	test_motion_ignored_in_daylight();
	test_new_motion_restarts_the_timer();
	test_motion_active_at_start_is_ignored();
	test_switching_from_on_to_motion_times_out();
	test_brightness_button();
	test_colour_button();
	test_buttons_ignored_while_off();
	test_saved_settings();

	if (failures) {
		printf("%d failure(s)\n", failures);
		return 1;
	}
	printf("light_policy: all tests passed\n");
	return 0;
}
