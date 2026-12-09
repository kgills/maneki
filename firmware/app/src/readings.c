#include "readings.h"

#include <zephyr/device.h>
#include <zephyr/devicetree.h>
#include <zephyr/drivers/adc.h>
#include <zephyr/drivers/sensor.h>
#include <zephyr/sys/util.h>

/* The supply is measured through the chip's internal VDDH / 5 input. */
#define SUPPLY_DIVIDER 5

static const struct device *const die_temp = DEVICE_DT_GET_ONE(nordic_nrf_temp);
static const struct adc_dt_spec supply = ADC_DT_SPEC_GET(DT_PATH(zephyr_user));

int readings_init(void)
{
	if (!device_is_ready(die_temp) || !adc_is_ready_dt(&supply)) {
		return -ENODEV;
	}

	return adc_channel_setup_dt(&supply);
}

int readings_die_temperature(int16_t *centi_celsius)
{
	struct sensor_value value;
	int err;

	err = sensor_sample_fetch(die_temp);
	if (err) {
		return err;
	}
	err = sensor_channel_get(die_temp, SENSOR_CHAN_DIE_TEMP, &value);
	if (err) {
		return err;
	}

	/* val1 is whole degrees, val2 is millionths of a degree. */
	*centi_celsius = (int16_t)(value.val1 * 100 + value.val2 / 10000);

	return 0;
}

int readings_supply_voltage(uint16_t *millivolts)
{
	int16_t raw = 0;
	int32_t mv;
	struct adc_sequence sequence = {
		.buffer = &raw,
		.buffer_size = sizeof(raw),
	};
	int err;

	err = adc_sequence_init_dt(&supply, &sequence);
	if (err) {
		return err;
	}
	err = adc_read_dt(&supply, &sequence);
	if (err) {
		return err;
	}

	mv = MAX(raw, 0);
	err = adc_raw_to_millivolts_dt(&supply, &mv);
	if (err < 0) {
		return err;
	}

	*millivolts = (uint16_t)CLAMP(mv * SUPPLY_DIVIDER, 0, UINT16_MAX);

	return 0;
}
