/*
 * Transmit power control.
 *
 * Every fourth report is a slot: it is advertised as scannable, which
 * Neko's scanner answers with a scan request. The controller reports each scan request
 * with the signal strength it arrived at. Radio paths lose the same in both
 * directions, so that strength tells the node how strongly Neko hears it.
 *
 * Rules:
 * - Full power after a reset.
 * - Full power again after any slot in which Neko was not heard.
 * - Up at once when more power is wanted, down one level per slot.
 */

#include "power_control.h"

#include <errno.h>
#include <string.h>

#include <zephyr/bluetooth/addr.h>
#include <zephyr/bluetooth/bluetooth.h>
#include <zephyr/bluetooth/conn.h>
#include <zephyr/bluetooth/hci.h>
#include <zephyr/bluetooth/hci_vs.h>
#include <zephyr/logging/log.h>
#include <zephyr/net_buf.h>
#include <zephyr/sys/atomic.h>
#include <zephyr/sys/byteorder.h>
#include <zephyr/sys/util.h>

LOG_MODULE_REGISTER(power_control, LOG_LEVEL_INF);

/* The nRF52840's power levels in dBm, strongest first. -40 is left out. */
static const int8_t levels[] = {8, 7, 6, 5, 4, 3, 2, 0, -4, -8, -12, -16, -20};

/* Index into levels[]. */
static uint8_t level;

/* The scan request of the last slot, for the report. */
static int8_t last_rssi;
static bool last_heard;

/* Only this scanner counts as Neko. If unset, power control is off. */
static bt_addr_le_t neko_address;
static bool neko_address_set;

/*
 * Set by the Bluetooth stack's thread, read by the main thread. Single
 * readings of one path differ by 10 dB or more, so a slot collects a few
 * and the weakest one is used.
 */
static K_SEM_DEFINE(slot_done, 0, 1);
static atomic_t readings;
static atomic_t weakest_rssi;
static atomic_t neko_connected;

static bool on_vendor_event(struct net_buf_simple *buf)
{
	const struct bt_hci_evt_vs *header;
	const struct bt_hci_evt_vs_scan_req_rx *event;
	bool from_neko;

	if (buf->len < sizeof(*header) + sizeof(*event)) {
		return false;
	}
	header = net_buf_simple_pull_mem(buf, sizeof(*header));
	if (header->subevent != BT_HCI_EVT_VS_SCAN_REQ_RX) {
		return false;
	}
	event = (const void *)buf->data;

	from_neko = neko_address_set && bt_addr_le_eq(&event->addr, &neko_address);
	if (from_neko) {
		if (atomic_get(&readings) == 0 || event->rssi < atomic_get(&weakest_rssi)) {
			atomic_set(&weakest_rssi, event->rssi);
		}
		if (atomic_inc(&readings) + 1 >= CONFIG_WHISKER_POWER_READINGS) {
			k_sem_give(&slot_done);
		}
	}
	if (IS_ENABLED(CONFIG_LOG)) {
		char address[BT_ADDR_LE_STR_LEN];

		bt_addr_le_to_str(&event->addr, address, sizeof(address));
		LOG_INF("scan request from %s at %d dBm%s", address, event->rssi,
			from_neko ? "" : ", ignored");
	}

	return true;
}

#if defined(CONFIG_BT_CONN)
static void on_connected(struct bt_conn *conn, uint8_t err)
{
	ARG_UNUSED(conn);

	if (!err) {
		atomic_set(&neko_connected, 1);
		k_sem_give(&slot_done);
	}
}

BT_CONN_CB_DEFINE(power_control_callbacks) = {
	.connected = on_connected,
};
#endif /* CONFIG_BT_CONN */

/*
 * The power the node should send at, given how strongly it heard Neko.
 * If both sent at the same power, Neko would hear the node at `rssi`.
 */
static int wanted_power(int rssi)
{
	return CONFIG_WHISKER_POWER_TARGET_RSSI - rssi + CONFIG_WHISKER_NEKO_TX_POWER;
}

static void update_level(int rssi)
{
	const int wanted = wanted_power(rssi);
	uint8_t lowest = 0;

	/* The weakest level that is still at least the wanted power. */
	for (uint8_t i = 0; i < ARRAY_SIZE(levels); i++) {
		if (levels[i] >= wanted) {
			lowest = i;
		}
	}

	if (lowest > level) {
		level++;
	} else {
		level = lowest;
	}
}

int power_control_apply(void)
{
	struct bt_hci_cp_vs_write_tx_power_level *cp;
	struct net_buf *buf;

	if (!neko_address_set) {
		return 0;
	}

	/* Before advertising starts, so that no scan request is missed. */
	k_sem_reset(&slot_done);
	atomic_set(&readings, 0);
	atomic_set(&neko_connected, 0);

	buf = bt_hci_cmd_alloc(K_FOREVER);
	if (!buf) {
		return -ENOBUFS;
	}
	cp = net_buf_add(buf, sizeof(*cp));
	cp->handle_type = BT_HCI_VS_LL_HANDLE_TYPE_ADV;
	cp->handle = sys_cpu_to_le16(0);
	cp->tx_power_level = levels[level];

	return bt_hci_cmd_send_sync(BT_HCI_OP_VS_WRITE_TX_POWER_LEVEL, buf, NULL);
}

bool power_control_slot(k_timeout_t timeout)
{
	int count;

	(void)k_sem_take(&slot_done, timeout);
	count = (int)atomic_get(&readings);

	last_heard = false;
	if (count > 0) {
		const int rssi = (int)atomic_get(&weakest_rssi);

		last_rssi = (int8_t)rssi;
		last_heard = true;
		update_level(rssi);
		LOG_INF("%d scan requests, weakest %d dBm, next power %d dBm", count, rssi,
			levels[level]);
	} else if (atomic_get(&neko_connected)) {
		LOG_INF("Neko connected, power stays at %d dBm", levels[level]);
	} else {
		level = 0;
		LOG_INF("Neko not heard, next power %d dBm", levels[level]);
		return false;
	}

	return true;
}

bool power_control_active(void)
{
	return neko_address_set;
}

int8_t power_control_tx_power(void)
{
	return levels[level];
}

bool power_control_heard(int8_t *rssi)
{
	*rssi = last_rssi;

	return last_heard;
}

int power_control_init(void)
{
	struct bt_hci_cp_vs_set_scan_req_reports *cp;
	struct net_buf *buf;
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

	err = bt_hci_register_vnd_evt_cb(on_vendor_event);
	if (err) {
		return err;
	}

	buf = bt_hci_cmd_alloc(K_FOREVER);
	if (!buf) {
		return -ENOBUFS;
	}
	cp = net_buf_add(buf, sizeof(*cp));
	cp->enable = BT_HCI_VS_SCAN_REQ_REPORTS_ENABLED;
	err = bt_hci_cmd_send_sync(BT_HCI_OP_VS_SET_SCAN_REQ_REPORTS, buf, NULL);
	if (err) {
		return err;
	}

	/* Only now, so that a failure above leaves power control off. */
	bt_addr_le_copy(&neko_address, &address);
	neko_address_set = true;

	return 0;
}
