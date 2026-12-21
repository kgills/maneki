#ifndef WHISKER_USB_WINDOW_H_
#define WHISKER_USB_WINDOW_H_

/*
 * Reset the chip once if USB power is present. Call first in main().
 *
 * After flashing, the UF2 bootloader starts the application without a chip
 * reset. USB then does not start (seen with bootloader 0.6.0; exact cause
 * not known), while it does after a reset.
 *
 * Does nothing while the running image is an update on trial: MCUboot would
 * take a reset before the image confirms itself as a failed update. Call it
 * again once the image is confirmed.
 */
void usb_window_reset_once(void);

/*
 * Show a USB serial port for as long as USB power is present. A computer
 * that opens the port at 1200 baud and closes it restarts the module into
 * its UF2 bootloader. On battery the USB peripheral stays off.
 *
 * Returns 0 or a negative error code.
 */
int usb_window_init(void);

#endif /* WHISKER_USB_WINDOW_H_ */
