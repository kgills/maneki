#ifndef WHISKER_USB_COMMAND_H_
#define WHISKER_USB_COMMAND_H_

/*
 * Commands on the USB serial port, one per line. "oob" answers with the
 * node's out-of-band pairing data (pairing.h), or "error <code>". Exists
 * only while USB power is present, like the port.
 */
int usb_command_init(void);

#endif /* WHISKER_USB_COMMAND_H_ */
