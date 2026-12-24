/*
 * Connection slot prototype: limits how long a connection may last. There is
 * nothing to do on a connection yet, so the limit is all that is here.
 */

#include "slot.h"

#include <zephyr/bluetooth/conn.h>
#include <zephyr/bluetooth/hci.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>

LOG_MODULE_REGISTER(slot, LOG_LEVEL_INF);

/* Neko disconnects sooner; this protects the battery when it does not. */
#define CONNECTION_LIMIT K_SECONDS(CONFIG_WHISKER_CONNECT_LIMIT_S)

static void end_connection(struct bt_conn *conn, void *data)
{
	ARG_UNUSED(data);

	(void)bt_conn_disconnect(conn, BT_HCI_ERR_REMOTE_USER_TERM_CONN);
}

static void limit_reached(struct k_work *work)
{
	ARG_UNUSED(work);

	LOG_WRN("connection open too long, closing it");
	bt_conn_foreach(BT_CONN_TYPE_LE, end_connection, NULL);
}

static K_WORK_DELAYABLE_DEFINE(limit_work, limit_reached);

static void on_connected(struct bt_conn *conn, uint8_t err)
{
	ARG_UNUSED(conn);

	if (err) {
		LOG_WRN("connection failed (err 0x%02x)", err);
		return;
	}
	LOG_INF("connected");
	k_work_reschedule(&limit_work, CONNECTION_LIMIT);
}

static void on_disconnected(struct bt_conn *conn, uint8_t reason)
{
	ARG_UNUSED(conn);

	LOG_INF("disconnected (reason 0x%02x)", reason);
	k_work_cancel_delayable(&limit_work);
}

BT_CONN_CB_DEFINE(slot_callbacks) = {
	.connected = on_connected,
	.disconnected = on_disconnected,
};
