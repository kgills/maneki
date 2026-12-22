#ifndef WHISKER_SLOT_H_
#define WHISKER_SLOT_H_

#include <stdbool.h>
#include <stdint.h>

/*
 * True if the report with this packet id is a power control slot. The packet
 * id wraps at 256, which 4 divides, so slots stay evenly spaced. How often a
 * report is connectable is set apart from this (CONFIG_WHISKER_CONNECT_EVERY).
 */
static inline bool slot_is_due(uint8_t packet_id)
{
	return packet_id % 4 == 0;
}

#endif /* WHISKER_SLOT_H_ */
