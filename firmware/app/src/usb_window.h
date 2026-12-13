#ifndef WHISKER_USB_WINDOW_H_
#define WHISKER_USB_WINDOW_H_

/*
 * Show a USB serial port for as long as USB power is present. A computer
 * that opens the port at 1200 baud and closes it restarts the module into
 * its UF2 bootloader. On battery the USB peripheral stays off.
 *
 * Returns 0 or a negative error code.
 */
int usb_window_init(void);

#endif /* WHISKER_USB_WINDOW_H_ */
