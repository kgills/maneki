#ifndef WHISKER_PAIRING_H_
#define WHISKER_PAIRING_H_

#include <stddef.h>

/*
 * Pairing with Neko (docs/downlink.md): LE Secure Connections with
 * out-of-band data passed over USB, so pairing needs physical access and is
 * authenticated. Loads the stored bond. Call after bt_enable().
 */
int pairing_init(void);

/*
 * Make new out-of-band data and write it to buf as one line:
 * "oob <address> <public|random> <random value> <confirm value>", the two
 * values as 32 hex digits in the order Bluetooth sends them. Only on USB
 * power. The data stays valid for one pairing, until the next call, or
 * until a reset.
 */
int pairing_oob_line(char *buf, size_t len);

#endif /* WHISKER_PAIRING_H_ */
