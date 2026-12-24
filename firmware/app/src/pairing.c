/*
 * Pairing with Neko: LE Secure Connections with out-of-band (OOB) data. The
 * node has no display or keys, so its OOB data goes over USB to Neko
 * (usb_command.c), and Neko loads it before pairing over the radio. That
 * makes the pairing authenticated: a device in radio range cannot take part
 * without the data. Pairing without it is refused (Secure Connections Only,
 * security level 4), and so is any pairing without USB power.
 *
 * The bond is kept in the storage partition, which flashing over USB does
 * not touch. One bond only: pairing again replaces it.
 */

#include "pairing.h"

#include <errno.h>
#include <stdio.h>

#include <zephyr/bluetooth/bluetooth.h>
#include <zephyr/bluetooth/conn.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/settings/settings.h>
#include <zephyr/sys/util.h>

#include <hal/nrf_power.h>

LOG_MODULE_REGISTER(pairing, LOG_LEVEL_INF);

static K_MUTEX_DEFINE(oob_lock);
static struct bt_le_oob oob_local;
static bool oob_ready;

static bool usb_powered(void)
{
	return nrf_power_usbregstatus_vbusdet_get(NRF_POWER);
}

/* One use only, so that the data cannot pair a second device later. */
static void oob_forget(void)
{
	k_mutex_lock(&oob_lock, K_FOREVER);
	oob_ready = false;
	k_mutex_unlock(&oob_lock);
}

int pairing_oob_line(char *buf, size_t len)
{
	char addr[BT_ADDR_STR_LEN];
	char r[2 * sizeof(oob_local.le_sc_data.r) + 1];
	char c[2 * sizeof(oob_local.le_sc_data.c) + 1];
	int err;
	int n;

	if (!usb_powered()) {
		return -EPERM;
	}

	k_mutex_lock(&oob_lock, K_FOREVER);
	err = bt_le_oob_get_local(BT_ID_DEFAULT, &oob_local);
	if (!err) {
		/*
		 * Not bt_le_oob_set_sc_flag(): that flag says the node holds
		 * Neko's OOB data, which it does not. Neko's flag alone selects
		 * OOB pairing; set both, and Zephyr asks for both sides' data.
		 */
		oob_ready = true;
		bt_addr_to_str(&oob_local.addr.a, addr, sizeof(addr));
		bin2hex(oob_local.le_sc_data.r, sizeof(oob_local.le_sc_data.r), r, sizeof(r));
		bin2hex(oob_local.le_sc_data.c, sizeof(oob_local.le_sc_data.c), c, sizeof(c));
	}
	k_mutex_unlock(&oob_lock);
	if (err) {
		return err;
	}

	n = snprintf(buf, len, "oob %s %s %s %s", addr,
		     oob_local.addr.type == BT_ADDR_LE_PUBLIC ? "public" : "random", r, c);
	if (n < 0 || (size_t)n >= len) {
		return -ENOMEM;
	}

	LOG_INF("out-of-band data ready");
	return 0;
}

static enum bt_security_err pairing_accept(struct bt_conn *conn,
					   const struct bt_conn_pairing_feat *const feat)
{
	ARG_UNUSED(conn);
	ARG_UNUSED(feat);

	if (!usb_powered()) {
		LOG_WRN("pairing refused: no USB power");
		return BT_SECURITY_ERR_PAIR_NOT_ALLOWED;
	}
	if (!oob_ready) {
		LOG_WRN("pairing refused: no out-of-band data given");
		return BT_SECURITY_ERR_OOB_NOT_AVAILABLE;
	}

	return BT_SECURITY_ERR_SUCCESS;
}

/* Neko holds this node's data; the node holds none of Neko's. */
static void oob_data_request(struct bt_conn *conn, struct bt_conn_oob_info *info)
{
	int err = -EINVAL;

	k_mutex_lock(&oob_lock, K_FOREVER);
	if (oob_ready && info->type == BT_CONN_OOB_LE_SC &&
	    info->lesc.oob_config == BT_CONN_OOB_LOCAL_ONLY) {
		err = bt_le_oob_set_sc_data(conn, &oob_local.le_sc_data, NULL);
	}
	k_mutex_unlock(&oob_lock);

	if (err) {
		LOG_WRN("out-of-band data not given (err %d)", err);
		bt_conn_auth_cancel(conn);
	}
}

static void auth_cancel(struct bt_conn *conn)
{
	ARG_UNUSED(conn);

	LOG_WRN("pairing cancelled");
}

static void pairing_complete(struct bt_conn *conn, bool bonded)
{
	ARG_UNUSED(conn);

	oob_forget();
	LOG_INF("paired%s", bonded ? " and bonded" : "");
}

static void pairing_failed(struct bt_conn *conn, enum bt_security_err reason)
{
	ARG_UNUSED(conn);

	oob_forget();
	LOG_WRN("pairing failed (reason %d)", reason);
}

static void security_changed(struct bt_conn *conn, bt_security_t level, enum bt_security_err err)
{
	ARG_UNUSED(conn);

	if (err) {
		LOG_WRN("link not encrypted (err %d)", err);
	} else {
		LOG_INF("link security level %d", level);
	}
}

BT_CONN_CB_DEFINE(pairing_conn_callbacks) = {
	.security_changed = security_changed,
};

static const struct bt_conn_auth_cb auth_callbacks = {
	.pairing_accept = pairing_accept,
	.oob_data_request = oob_data_request,
	.cancel = auth_cancel,
};

static struct bt_conn_auth_info_cb auth_info_callbacks = {
	.pairing_complete = pairing_complete,
	.pairing_failed = pairing_failed,
};

int pairing_init(void)
{
	int err;

	err = bt_conn_auth_cb_register(&auth_callbacks);
	if (err) {
		return err;
	}
	err = bt_conn_auth_info_cb_register(&auth_info_callbacks);
	if (err) {
		return err;
	}

	/*
	 * The bond, and the node's Bluetooth identity. Only Bluetooth's own
	 * settings: the lamp variant loads its own before this.
	 */
	return settings_load_subtree("bt");
}
