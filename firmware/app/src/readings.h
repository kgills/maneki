/* Readings a Whisker can take on the bare module, with no carrier board. */

#ifndef WHISKER_READINGS_H_
#define WHISKER_READINGS_H_

#include <stdint.h>

/** Prepare the temperature sensor and the ADC. Returns 0 or a negative errno. */
int readings_init(void);

/**
 * Temperature of the nRF52840 die, in hundredths of a degree Celsius.
 *
 * This is the chip, not the room: it reads a little high and lags the air
 * around it. Returns 0 or a negative errno.
 */
int readings_die_temperature(int16_t *centi_celsius);

/** Supply (battery or USB) voltage in millivolts. Returns 0 or a negative errno. */
int readings_supply_voltage(uint16_t *millivolts);

#endif /* WHISKER_READINGS_H_ */
