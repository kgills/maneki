#include "light.h"

#include <zephyr/devicetree.h>
#include <zephyr/drivers/adc.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/drivers/pwm.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/settings/settings.h>
#include <zephyr/sys/util.h>

#include "light_policy.h"

LOG_MODULE_REGISTER(light, LOG_LEVEL_INF);

#define USER DT_PATH(zephyr_user)

/*
 * The inputs are read this long after the last edge on any of them, so a
 * glitch or contact bounce shorter than this is not seen.
 */
#define SETTLE K_MSEC(20)

/* Changed settings are written once the buttons have been left alone. */
#define SAVE_DELAY K_SECONDS(5)

static const struct gpio_dt_spec switch_on = GPIO_DT_SPEC_GET(USER, switch_on_gpios);
static const struct gpio_dt_spec switch_motion = GPIO_DT_SPEC_GET(USER, switch_motion_gpios);
static const struct gpio_dt_spec brightness = GPIO_DT_SPEC_GET(USER, brightness_gpios);
static const struct gpio_dt_spec colour = GPIO_DT_SPEC_GET(USER, colour_gpios);
static const struct gpio_dt_spec motion = GPIO_DT_SPEC_GET(USER, motion_gpios);

static const struct gpio_dt_spec *const inputs[] = {
	&switch_on, &switch_motion, &brightness, &colour, &motion,
};

static const struct pwm_dt_spec warm = PWM_DT_SPEC_GET_BY_IDX(USER, 0);
static const struct pwm_dt_spec white = PWM_DT_SPEC_GET_BY_IDX(USER, 1);
static const struct adc_dt_spec sensor = ADC_DT_SPEC_GET_BY_IDX(USER, 1);

static struct light_policy policy;
static struct gpio_callback input_callback;
static bool stopped;

/* Saved settings, as loaded. 0xff: nothing saved, which gives the defaults. */
static uint8_t saved_level = 0xff;
static uint8_t saved_colour = 0xff;

static void evaluate(struct k_work *work);
static void save(struct k_work *work);

static K_WORK_DELAYABLE_DEFINE(evaluate_work, evaluate);
static K_WORK_DELAYABLE_DEFINE(save_work, save);

static int settings_set(const char *name, size_t len, settings_read_cb read_cb, void *cb_arg)
{
	uint8_t *value;

	if (settings_name_steq(name, "level", NULL)) {
		value = &saved_level;
	} else if (settings_name_steq(name, "colour", NULL)) {
		value = &saved_colour;
	} else {
		return -ENOENT;
	}
	if (len != sizeof(*value)) {
		return -EINVAL;
	}

	return read_cb(cb_arg, value, sizeof(*value)) < 0 ? -EIO : 0;
}

SETTINGS_STATIC_HANDLER_DEFINE(light, "light", NULL, settings_set, NULL, NULL);

static void save(struct k_work *work)
{
	int err = 0;

	ARG_UNUSED(work);

	if (policy.level != saved_level) {
		saved_level = policy.level;
		err = settings_save_one("light/level", &saved_level, sizeof(saved_level));
	}
	if (policy.colour != saved_colour) {
		saved_colour = policy.colour;
		err = err ?: settings_save_one("light/colour", &saved_colour, sizeof(saved_colour));
	}
	if (err) {
		LOG_ERR("settings not saved (err %d)", err);
	}
}

/* True if the light sensor reads below the threshold, or cannot be read. */
static bool is_dark(void)
{
	int16_t raw = 0;
	int32_t mv;
	struct adc_sequence sequence = {
		.buffer = &raw,
		.buffer_size = sizeof(raw),
	};

	if (adc_sequence_init_dt(&sensor, &sequence) || adc_read_dt(&sensor, &sequence)) {
		LOG_WRN("no light reading");
		return true;
	}
	mv = MAX(raw, 0);
	if (adc_raw_to_millivolts_dt(&sensor, &mv) < 0) {
		return true;
	}
	LOG_DBG("light sensor %d mV", mv);

	return mv < CONFIG_WHISKER_LIGHT_DARK_MILLIVOLTS;
}

static void set_strip(const struct pwm_dt_spec *strip, uint8_t percent)
{
	int err = pwm_set_pulse_dt(strip, (uint32_t)((uint64_t)strip->period * percent / 100U));

	if (err) {
		LOG_ERR("LED strip not set (err %d)", err);
	}
}

static void evaluate(struct k_work *work)
{
	static uint8_t last_warm, last_white;
	struct light_outputs out;
	struct light_inputs in = {
		.mode = gpio_pin_get_dt(&switch_on) > 0       ? LIGHT_MODE_ON
			: gpio_pin_get_dt(&switch_motion) > 0 ? LIGHT_MODE_MOTION
							      : LIGHT_MODE_OFF,
		.motion = gpio_pin_get_dt(&motion) > 0,
		.brightness = gpio_pin_get_dt(&brightness) > 0,
		.colour = gpio_pin_get_dt(&colour) > 0,
	};
	const int64_t now = k_uptime_get();

	ARG_UNUSED(work);

	if (stopped) {
		return;
	}
	/*
	 * Only when it can matter: the lamp is off and something has moved.
	 * A reading with the LEDs lit would be of their own light.
	 */
	if (!light_policy_lit(&policy) && in.mode == LIGHT_MODE_MOTION && in.motion) {
		in.dark = is_dark();
	}

	light_policy_update(&policy, &in, now, &out);

	if (out.warm_percent != last_warm || out.white_percent != last_white) {
		set_strip(&warm, out.warm_percent);
		set_strip(&white, out.white_percent);
		last_warm = out.warm_percent;
		last_white = out.white_percent;
		LOG_INF("warm %u %%, white %u %%", out.warm_percent, out.white_percent);
	}
	if (out.save) {
		k_work_reschedule(&save_work, SAVE_DELAY);
	}
	if (out.timer) {
		k_work_reschedule(&evaluate_work, K_MSEC(MAX(out.timer_at_ms - now, 0)));
	}
}

static void on_input(const struct device *port, struct gpio_callback *cb, uint32_t pins)
{
	ARG_UNUSED(port);
	ARG_UNUSED(cb);
	ARG_UNUSED(pins);

	k_work_reschedule(&evaluate_work, SETTLE);
}

int light_init(void)
{
	uint32_t pins = 0;
	int err;

	if (!pwm_is_ready_dt(&warm) || !pwm_is_ready_dt(&white) || !adc_is_ready_dt(&sensor)) {
		return -ENODEV;
	}
	/* LEDs off before anything else can fail. */
	set_strip(&warm, 0);
	set_strip(&white, 0);

	err = adc_channel_setup_dt(&sensor);
	if (err) {
		return err;
	}

	/* Without the saved settings the lamp still works, from the defaults. */
	err = settings_subsys_init();
	err = err ?: settings_load_subtree("light");
	if (err) {
		LOG_ERR("settings not loaded (err %d)", err);
	}
	light_policy_init(&policy, CONFIG_WHISKER_LIGHT_ON_TIME_S * MSEC_PER_SEC, saved_level,
			  saved_colour);
	saved_level = policy.level;
	saved_colour = policy.colour;

	/* All five inputs are on one port (light.overlay). */
	ARRAY_FOR_EACH(inputs, i) {
		if (!gpio_is_ready_dt(inputs[i]) || inputs[i]->port != inputs[0]->port) {
			return -ENODEV;
		}
		err = gpio_pin_configure_dt(inputs[i], GPIO_INPUT);
		err = err ?: gpio_pin_interrupt_configure_dt(inputs[i], GPIO_INT_EDGE_BOTH);
		if (err) {
			return err;
		}
		pins |= BIT(inputs[i]->pin);
	}
	gpio_init_callback(&input_callback, on_input, pins);
	err = gpio_add_callback(inputs[0]->port, &input_callback);
	if (err) {
		return err;
	}

	k_work_reschedule(&evaluate_work, K_NO_WAIT);

	return 0;
}

void light_prepare_poweroff(void)
{
	static const struct gpio_dt_spec *const wake[] = {
		&switch_on,
		&switch_motion,
		&brightness,
		&colour,
	};
	struct k_work_sync sync;

	stopped = true;
	k_work_cancel_delayable_sync(&evaluate_work, &sync);
	set_strip(&warm, 0);
	set_strip(&white, 0);
	k_work_flush_delayable(&save_work, &sync);

	/* The motion sensor must not wake a flat cell every time someone passes. */
	gpio_remove_callback(inputs[0]->port, &input_callback);
	gpio_pin_interrupt_configure_dt(&motion, GPIO_INT_DISABLE);

	/* Wake when a button or the switch leaves the state it is in now. */
	ARRAY_FOR_EACH(wake, i) {
		const bool active = gpio_pin_get_dt(wake[i]) > 0;

		gpio_pin_interrupt_configure_dt(wake[i], active ? GPIO_INT_LEVEL_INACTIVE
								: GPIO_INT_LEVEL_ACTIVE);
	}
}
