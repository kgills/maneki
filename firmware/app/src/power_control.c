/*
 * Transmit power control.
 *
 * Every fourth report is a slot: it is advertised as scannable, which
 * Neko's scanner answers with a scan request. An answer proves that Neko
 * heard the node. Slots are sent weaker than the other reports, so an
 * answered slot shows that those have power to spare. The rules are in
 * lib/power_policy.
 */

#include "power_control.h"

#include <errno.h>
#include <string.h>

#include <zephyr/bluetooth/hci.h>
#include <zephyr/bluetooth/hci_vs.h>
#include <zephyr/logging/log.h>
#include <zephyr/net_buf.h>
#include <zephyr/sys/atomic.h>
#include <zephyr/sys/byteorder.h>

#include "power_policy.h"

LOG_MODULE_REGISTER(power_control, LOG_LEVEL_INF);

static struct power_policy policy;

/* The power of the burst being sent, in dBm. */
static int8_t current_dbm;

/* Only this scanner counts as Neko. If unset, power control is off. */
static bt_addr_le_t neko_address;
static bool neko_address_set;

/* Set by the Bluetooth stack's thread, read by the main thread. */
static K_SEM_DEFINE(slot_done, 0, 1);
static atomic_t readings;
static atomic_t neko_connected;

void power_control_scanned(const bt_addr_le_t *addr)
{
	/* The controller answers Neko only, but may still report others. */
	const bool from_neko = neko_address_set && bt_addr_le_eq(addr, &neko_address);

	if (from_neko && atomic_inc(&readings) + 1 >= CONFIG_WHISKER_POWER_READINGS) {
		k_sem_give(&slot_done);
	}
	if (IS_ENABLED(CONFIG_LOG)) {
		char address[BT_ADDR_LE_STR_LEN];

		bt_addr_le_to_str(addr, address, sizeof(address));
		LOG_INF("scan request from %s%s", address, from_neko ? "" : ", ignored");
	}
}

void power_control_connected(void)
{
	atomic_set(&neko_connected, 1);
	k_sem_give(&slot_done);
}

int power_control_apply(struct bt_le_ext_adv *adv, enum power_control_burst burst)
{
	struct bt_hci_cp_vs_write_tx_power_level *cp;
	struct net_buf *buf;
	uint8_t handle;
	int err;

	if (!neko_address_set) {
		return 0;
	}

	switch (burst) {
	case POWER_CONTROL_SLOT:
		current_dbm = power_policy_slot_dbm(&policy);
		break;
	case POWER_CONTROL_RESEND:
		current_dbm = power_policy_full_dbm();
		break;
	default:
		current_dbm = power_policy_report_dbm(&policy);
		break;
	}

	/* Before advertising starts, so that no scan request is missed. */
	k_sem_reset(&slot_done);
	atomic_set(&readings, 0);
	atomic_set(&neko_connected, 0);

	err = bt_hci_get_adv_handle(adv, &handle);
	if (err) {
		return err;
	}

	buf = bt_hci_cmd_alloc(K_FOREVER);
	if (!buf) {
		return -ENOBUFS;
	}
	cp = net_buf_add(buf, sizeof(*cp));
	cp->handle_type = BT_HCI_VS_LL_HANDLE_TYPE_ADV;
	cp->handle = sys_cpu_to_le16(handle);
	cp->tx_power_level = current_dbm;

	return bt_hci_cmd_send_sync(BT_HCI_OP_VS_WRITE_TX_POWER_LEVEL, buf, NULL);
}

bool power_control_slot(k_timeout_t timeout)
{
	bool connected;
	int count;

	(void)k_sem_take(&slot_done, timeout);
	count = (int)atomic_get(&readings);
	connected = atomic_get(&neko_connected) != 0;

	power_policy_slot_done(&policy, connected || count >= CONFIG_WHISKER_POWER_READINGS);
	LOG_INF("slot at %d dBm: %d scan requests%s; next reports %d dBm, slot %d dBm", current_dbm,
		count, connected ? ", connected" : "", power_policy_report_dbm(&policy),
		power_policy_slot_dbm(&policy));

	/* Nothing to gain from a resend if this was full power already. */
	return count > 0 || connected || current_dbm == power_policy_full_dbm();
}

bool power_control_active(void)
{
	return neko_address_set;
}

int8_t power_control_tx_power(void)
{
	return current_dbm;
}

int power_control_init(void)
{
	int err;

	bt_addr_le_t address = {.type = IS_ENABLED(CONFIG_WHISKER_NEKO_ADDRESS_RANDOM)
						? BT_ADDR_LE_RANDOM
						: BT_ADDR_LE_PUBLIC};

	if (strlen(CONFIG_WHISKER_NEKO_ADDRESS) == 0) {
		return 0;
	}
	err = bt_addr_from_str(CONFIG_WHISKER_NEKO_ADDRESS, &address.a);
	if (err) {
		return err;
	}

	/* The controller then answers nobody else in a slot. */
	err = bt_le_filter_accept_list_add(&address);
	if (err) {
		return err;
	}

	power_policy_init(&policy, CONFIG_WHISKER_POWER_MARGIN_DB, CONFIG_WHISKER_POWER_HOLD_SLOTS);

	/* Only now, so that a failure above leaves power control off. */
	bt_addr_le_copy(&neko_address, &address);
	neko_address_set = true;

	return 0;
}
