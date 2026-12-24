#ifndef WHISKER_LIGHT_H_
#define WHISKER_LIGHT_H_

/*
 * Lamp variant (docs/light/README.md): runs the lamp's switch, buttons,
 * sensors and LED strips. It works on its own from then on, whether or not
 * the radio does.
 *
 * Returns 0 or a negative error code.
 */
int light_init(void);

/*
 * Get ready for System OFF: LEDs off, and a button press or a move of the
 * switch starts the chip again. Call just before sys_poweroff().
 */
void light_prepare_poweroff(void);

#endif /* WHISKER_LIGHT_H_ */
