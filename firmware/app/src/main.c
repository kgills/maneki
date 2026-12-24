/*
 * Whisker firmware.
 *
 * Every report interval the node takes its readings and broadcasts them in
 * a short burst of BTHome v2 advertisements. See docs/protocol.md.
 */

#include <zephyr/bluetooth/bluetooth.h>
#include <zephyr/devicetree.h>
#include <zephyr/dfu/mcuboot.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/sys/poweroff.h>
#include <zephyr/sys/util.h>

#include <hal/nrf_power.h>

#include <app_version.h>

#include "bthome.h"
#include "light.h"
#include "pairing.h"
#include "usb_command.h"
#include "power_control.h"
#include "readings.h"
#include "slot.h"
#include "usb_window.h"

LOG_MODULE_REGISTER(whisker, LOG_LEVEL_INF);

/* How often a report is sent, and how long each burst of advertising lasts. */
#define REPORT_INTERVAL K_SECONDS(60)
#define BURST_DURATION  K_MSEC(1500)

/*
 * 100 to 150 ms between advertisements within a burst, in 0.625 ms units.
 * Every burst goes out on one advertising set of the application's own, so
 * that scan requests can be reported (power control). Its advertisements are
 * legacy ones, which every listener can receive.
 *
 * The parameters live in static storage, because a helper function returns
 * pointers to them; BT_LE_ADV_PARAM() would make a temporary instead.
 */
static const struct bt_le_adv_param burst_adv_param =
	BT_LE_ADV_PARAM_INIT(BT_LE_ADV_OPT_USE_IDENTITY, 160, 240, NULL);

/*
 * The same for a connection slot. Advertising stops when Neko connects, so
 * other listeners may then miss that report.
 */
static const struct bt_le_adv_param slot_adv_param =
	BT_LE_ADV_PARAM_INIT(BT_LE_ADV_OPT_USE_IDENTITY | BT_LE_ADV_OPT_CONN, 160, 240, NULL);

/*
 * A power control slot: scannable, and only Neko's listener, the one device
 * on the filter accept list, gets an answer. Not connectable.
 */
static const struct bt_le_adv_param scan_slot_adv_param =
	BT_LE_ADV_PARAM_INIT(BT_LE_ADV_OPT_USE_IDENTITY | BT_LE_ADV_OPT_SCANNABLE |
				     BT_LE_ADV_OPT_FILTER_SCAN_REQ | BT_LE_ADV_OPT_NOTIFY_SCAN_REQ,
			     160, 240, NULL);

/*
 * A report between power control slots that Neko's listener can connect to
 * (prototype). Scan requests are not reported: they count in slots only.
 */
static const struct bt_le_adv_param filtered_connect_adv_param =
	BT_LE_ADV_PARAM_INIT(BT_LE_ADV_OPT_USE_IDENTITY | BT_LE_ADV_OPT_CONN |
				     BT_LE_ADV_OPT_FILTER_SCAN_REQ | BT_LE_ADV_OPT_FILTER_CONN,
			     160, 240, NULL);

/* A power control slot that Neko's listener can also connect to (prototype). */
static const struct bt_le_adv_param filtered_slot_adv_param = BT_LE_ADV_PARAM_INIT(
	BT_LE_ADV_OPT_USE_IDENTITY | BT_LE_ADV_OPT_CONN | BT_LE_ADV_OPT_FILTER_SCAN_REQ |
		BT_LE_ADV_OPT_FILTER_CONN | BT_LE_ADV_OPT_NOTIFY_SCAN_REQ,
	160, 240, NULL);

/*
 * The module's VCC pin has its own 3.3 V regulator, which draws about 50 uA
 * while on. Nothing uses VCC yet, so it is held off. This needs the module's
 * pull-up on P0.13 removed (docs/pinout.md); with the pull-up fitted,
 * holding the pin low costs 600 uA.
 */
static const struct gpio_dt_spec vcc_enable =
	GPIO_DT_SPEC_GET(DT_PATH(zephyr_user), vcc_enable_gpios);

/*
 * Low-battery cut-off. Below 3.38 V the module draws 50 uA instead of 4 uA,
 * and below 3.3 V about 450 uA, because the chip can no longer regulate its
 * 3.3 V rail (docs/power.md). After this many reports in a row under the
 * threshold the firmware switches the chip off (System OFF) to spare the
 * cell. Plugging in USB or pressing reset starts it again.
 */
#define CUTOFF_MILLIVOLTS 3400
#define CUTOFF_REPORTS    3

static uint8_t service_data[BTHOME_MAX_SERVICE_DATA_LEN];

static struct bt_le_ext_adv *adv_set;

/* True while the burst on air is a power control slot. */
static atomic_t in_power_slot;

/*
 * True once the supply has read low for CUTOFF_REPORTS reports in a row.
 * A reading of 0 means "no reading" and is ignored. Readings taken on USB
 * power do not count: the cell is charging, and on a module without its
 * USB supply diode the chip's supply then sits below the cell.
 */
/*
 * A build that can receive updates confirms its own image once it has sent
 * a report: until then MCUboot treats a new image as on trial, and goes back
 * to the old one at the next reset (docs/downlink.md).
 */
static void confirm_image(void)
{
	int err;

	if (!IS_ENABLED(CONFIG_MCUBOOT_IMG_MANAGER) || boot_is_img_confirmed()) {
		return;
	}
	err = boot_write_img_confirmed();
	if (err) {
		LOG_ERR("image not confirmed (err %d)", err);
		return;
	}
	LOG_INF("image confirmed");
	if (IS_ENABLED(CONFIG_WHISKER_USB_WINDOW)) {
		/* The restart it skipped while the image was on trial. */
		usb_window_reset_once();
	}
}

static bool cell_is_flat(uint16_t supply)
{
	static uint8_t low_reports;

	if (supply == 0) {
		return false;
	}
	if (supply >= CUTOFF_MILLIVOLTS || nrf_power_usbregstatus_vbusdet_get(NRF_POWER)) {
		low_reports = 0;
		return false;
	}

	return ++low_reports >= CUTOFF_REPORTS;
}

/*
 * Build one report. Objects must be added in ascending object id order.
 * The supply reading is passed back in millivolts, or 0 if there is none.
 */
static size_t build_report(uint8_t packet_id, uint16_t *supply_out)
{
	struct bthome_buf buf;
	int16_t temperature;
	uint16_t supply;
	int err;

	*supply_out = 0;
	bthome_init(&buf, service_data, sizeof(service_data), false);
	err = bthome_add_packet_id(&buf, packet_id);

	if (readings_die_temperature(&temperature) == 0) {
		err = err ?: bthome_add_temperature(&buf, temperature);
	} else {
		LOG_WRN("no temperature reading");
	}

	if (readings_supply_voltage(&supply) == 0) {
		err = err ?: bthome_add_voltage(&buf, supply);
		*supply_out = supply;
	} else {
		LOG_WRN("no supply voltage reading");
	}

	if (IS_ENABLED(CONFIG_WHISKER_POWER_CONTROL) && power_control_active()) {
		err = err ?: bthome_add_count_int8(&buf, power_control_tx_power());
	}

	err = err
		      ?: bthome_add_firmware_version(&buf, APP_VERSION_MAJOR, APP_VERSION_MINOR,
						     APP_PATCHLEVEL);
	if (err) {
		LOG_ERR("report did not fit (err %d)", err);
	}

	return bthome_len(&buf);
}

static bool power_control_on(void)
{
	return IS_ENABLED(CONFIG_WHISKER_POWER_CONTROL) && power_control_active();
}

static void on_scanned(struct bt_le_ext_adv *adv, struct bt_le_ext_adv_scanned_info *info)
{
	ARG_UNUSED(adv);

	if (IS_ENABLED(CONFIG_WHISKER_POWER_CONTROL)) {
		power_control_scanned(info->addr);
	}
}

static void on_connected(struct bt_le_ext_adv *adv, struct bt_le_ext_adv_connected_info *info)
{
	ARG_UNUSED(adv);
	ARG_UNUSED(info);

	/* Between slots a connection says nothing about the slot's power. */
	if (IS_ENABLED(CONFIG_WHISKER_POWER_CONTROL) && atomic_get(&in_power_slot)) {
		power_control_connected();
	}
}

static const struct bt_le_ext_adv_cb adv_callbacks = {
	.scanned = on_scanned,
	.connected = on_connected,
};

/*
 * slot: a power control slot. connectable: Neko may connect to this report.
 * Without power control anyone may connect; with it, Neko's listener only.
 */
static const struct bt_le_adv_param *burst_param(bool slot, bool connectable)
{
	if (slot) {
		return connectable ? &filtered_slot_adv_param : &scan_slot_adv_param;
	}
	if (!connectable) {
		return &burst_adv_param;
	}

	return power_control_on() ? &filtered_connect_adv_param : &slot_adv_param;
}

/* True if Neko may connect to the report with this packet id. */
static bool connect_is_due(uint8_t packet_id)
{
#ifdef CONFIG_WHISKER_CONNECT_SLOT
	/* The packet id wraps at 256, so the spacing must divide it. */
	BUILD_ASSERT(256 % CONFIG_WHISKER_CONNECT_EVERY == 0);

	return packet_id % CONFIG_WHISKER_CONNECT_EVERY == 0;
#else
	ARG_UNUSED(packet_id);

	return false;
#endif
}

/* Send one burst. Sets *missed if Neko should have answered and did not. */
static int send_burst(uint8_t packet_id, enum power_control_burst burst, bool connectable,
		      uint16_t *supply_out, bool *missed)
{
	const bool slot = burst == POWER_CONTROL_SLOT && power_control_on();
	size_t len;
	int err;

	*missed = false;

	err = bt_le_ext_adv_update_param(adv_set, burst_param(slot, connectable));
	if (err) {
		return err;
	}

	/*
	 * After the parameters, which might reset it, and before the report is
	 * built, which names the power it is sent at.
	 */
	if (power_control_on()) {
		err = power_control_apply(adv_set, burst);
		if (err) {
			LOG_WRN("transmit power not set (err %d)", err);
		}
	}

	len = build_report(packet_id, supply_out);

	const struct bt_data ad[] = {
		BT_DATA_BYTES(BT_DATA_FLAGS, BT_LE_AD_GENERAL | BT_LE_AD_NO_BREDR),
		BT_DATA(BT_DATA_SVC_DATA16, service_data, len),
	};

	err = bt_le_ext_adv_set_data(adv_set, ad, ARRAY_SIZE(ad), NULL, 0);
	if (err) {
		return err;
	}
	err = bt_le_ext_adv_start(adv_set, BT_LE_EXT_ADV_START_DEFAULT);
	if (err) {
		return err;
	}
	if (slot) {
		/* The burst ends early once Neko has answered. */
		atomic_set(&in_power_slot, 1);
		*missed = !power_control_slot(BURST_DURATION);
		atomic_set(&in_power_slot, 0);
	} else {
		k_sleep(BURST_DURATION);
	}

	return bt_le_ext_adv_stop(adv_set);
}

static int send_report(uint8_t packet_id, uint16_t *supply_out)
{
	const bool slot = power_control_on() && slot_is_due(packet_id);
	bool missed;
	int err;

	err = send_burst(packet_id, slot ? POWER_CONTROL_SLOT : POWER_CONTROL_REPORT,
			 connect_is_due(packet_id), supply_out, &missed);
	if (!err && missed) {
		/* Same packet id, so Neko drops it if it did hear the first. */
		LOG_INF("report %u again at full power", packet_id);
		err = send_burst(packet_id, POWER_CONTROL_RESEND, false, supply_out, &missed);
	}

	return err;
}

int main(void)
{
	uint8_t packet_id = 0;
	uint16_t supply;
	int err;

	if (IS_ENABLED(CONFIG_WHISKER_USB_WINDOW)) {
		usb_window_reset_once();
	}

	LOG_INF("Whisker %s", APP_VERSION_STRING);

	err = gpio_pin_configure_dt(&vcc_enable, GPIO_OUTPUT_INACTIVE);
	if (err) {
		LOG_ERR("VCC regulator not switched off (err %d)", err);
	}

	err = readings_init();
	if (err) {
		LOG_ERR("readings unavailable (err %d)", err);
	}

	if (IS_ENABLED(CONFIG_WHISKER_LIGHT)) {
		/* Before the radio: the lamp must work whatever happens to it. */
		err = light_init();
		if (err) {
			LOG_ERR("lamp unavailable (err %d)", err);
		}
	}

	if (IS_ENABLED(CONFIG_WHISKER_USB_WINDOW)) {
		err = usb_window_init();
		if (err) {
			LOG_ERR("USB unavailable (err %d)", err);
		}
	}

	err = bt_enable(NULL);
	if (err) {
		LOG_ERR("Bluetooth failed to start (err %d)", err);
		return 0;
	}

	/* Before advertising: it loads the identity the advertisements use. */
	if (IS_ENABLED(CONFIG_WHISKER_PAIRING)) {
		err = pairing_init();
		err = err ?: usb_command_init();
		if (err) {
			LOG_ERR("pairing unavailable (err %d)", err);
		}
	}

	err = bt_le_ext_adv_create(&burst_adv_param, &adv_callbacks, &adv_set);
	if (err) {
		LOG_ERR("advertising set not created (err %d)", err);
		return 0;
	}

	if (IS_ENABLED(CONFIG_WHISKER_POWER_CONTROL)) {
		err = power_control_init();
		if (err) {
			LOG_ERR("power control unavailable (err %d)", err);
		}
	}

	for (;;) {
		err = send_report(packet_id, &supply);
		if (err) {
			LOG_ERR("report %u not sent (err %d)", packet_id, err);
		} else {
			LOG_INF("report %u sent", packet_id);
			confirm_image();
		}
		packet_id++;

		if (cell_is_flat(supply)) {
			LOG_WRN("supply %u mV, switching off", supply);
			if (IS_ENABLED(CONFIG_WHISKER_LIGHT)) {
				light_prepare_poweroff();
			}
			sys_poweroff();
		}
		k_sleep(REPORT_INTERVAL);
	}

	return 0;
}
