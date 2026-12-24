/*
 * What the lamp variant's LEDs do, given its switch, buttons and sensors.
 * See docs/light/README.md.
 *
 * The code has no dependencies beyond the C library, so it also builds and
 * is tested on a PC.
 */

#ifndef WHISKER_LIGHT_POLICY_H_
#define WHISKER_LIGHT_POLICY_H_

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** Brightness levels, counted from 0. */
#define LIGHT_POLICY_LEVELS 5

/** The slide switch. */
enum light_mode {
	LIGHT_MODE_OFF,
	LIGHT_MODE_ON,
	LIGHT_MODE_MOTION,
};

/** Which strips are lit. The colour button steps through them in this order. */
enum light_colour {
	LIGHT_COLOUR_WARM,
	LIGHT_COLOUR_BOTH,
	LIGHT_COLOUR_WHITE,
	LIGHT_COLOUR_COUNT,
};

/** The inputs as they are now, with glitches already removed. */
struct light_inputs {
	enum light_mode mode;
	/** The motion sensor's output is active. */
	bool motion;
	/** The brightness button is held down. */
	bool brightness;
	/** The colour button is held down. */
	bool colour;
	/**
	 * It is dark enough for motion to turn the light on. Only read while
	 * the LEDs are off, so it need not be measured while they are lit.
	 */
	bool dark;
};

struct light_outputs {
	/** Duty cycle of each strip, 0 to 100. */
	uint8_t warm_percent;
	uint8_t white_percent;
	/** The level or colour changed and should be saved. */
	bool save;
	/** Call light_policy_update() again at timer_at_ms, or on any change. */
	bool timer;
	int64_t timer_at_ms;
};

/** Policy state. Treat the fields as private, except level and colour. */
struct light_policy {
	uint32_t on_time_ms;
	uint8_t level;
	uint8_t colour;
	bool started;
	bool lit;
	enum light_mode mode;
	bool motion;
	bool brightness;
	bool colour_button;
	int64_t off_at_ms;
};

/**
 * Start with the LEDs off.
 *
 * @param on_time_ms how long the light stays on after motion stops.
 * @param level      saved brightness level; out of range gives the lowest.
 * @param colour     saved enum light_colour; out of range gives warm.
 */
void light_policy_init(struct light_policy *policy, uint32_t on_time_ms, uint8_t level,
		       uint8_t colour);

/**
 * Take the inputs at time @p now_ms and say what the LEDs should do.
 *
 * Call it whenever an input changes, and at the time it asks for.
 *
 * - Motion counts from the moment its input becomes active. An input that
 *   is already active at the first call is ignored until it has been
 *   inactive once: the sensor is not reliable just after power-up.
 * - The buttons act only while the LEDs are lit.
 */
void light_policy_update(struct light_policy *policy, const struct light_inputs *in, int64_t now_ms,
			 struct light_outputs *out);

/** True while the LEDs are lit. */
bool light_policy_lit(const struct light_policy *policy);

#ifdef __cplusplus
}
#endif

#endif /* WHISKER_LIGHT_POLICY_H_ */
