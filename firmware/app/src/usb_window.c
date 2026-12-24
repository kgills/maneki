#include "usb_window.h"

#include <zephyr/device.h>
#include <zephyr/dfu/mcuboot.h>
#include <zephyr/devicetree.h>
#include <zephyr/drivers/uart.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/sys/reboot.h>
#include <zephyr/usb/usbd.h>

#include <hal/nrf_power.h>

LOG_MODULE_REGISTER(usb_window, LOG_LEVEL_INF);

/*
 * pid.codes test id, for private use only. Whisker needs an id of its own
 * before any unit is given to someone else.
 */
#define USB_VID 0x1209
#define USB_PID 0x0001

/* In 2 mA units: 250 mA, which covers the module's battery charger. */
#define USB_MAX_POWER 125

/* Opening the port at this rate and closing it asks for the bootloader. */
#define BOOTLOADER_BAUD 1200

/*
 * Value the Adafruit bootloader looks for in GPREGRET after a reset, to
 * start with its UF2 drive. If no computer responds within 3 s it starts the
 * application again.
 */
#define BOOTLOADER_MAGIC_UF2 0x57

/* Same register: start the application at once, with no bootloader wait. */
#define BOOTLOADER_MAGIC_SKIP 0x6d

/*
 * Kept in GPREGRET2, which survives a software reset, so that
 * usb_window_reset_once() resets only once. The value is arbitrary.
 */
#define ALREADY_RESET_MAGIC 0xb7

/* Lets the computer finish closing the port before the module disappears. */
#define BOOTLOADER_DELAY K_MSEC(100)

USBD_DEVICE_DEFINE(whisker_usbd, DEVICE_DT_GET(DT_NODELABEL(zephyr_udc0)), USB_VID, USB_PID);
USBD_DESC_LANG_DEFINE(whisker_lang);
USBD_DESC_MANUFACTURER_DEFINE(whisker_mfr, "Maneki");
USBD_DESC_PRODUCT_DEFINE(whisker_product, "Whisker");
USBD_DESC_SERIAL_NUMBER_DEFINE(whisker_serial);
USBD_DESC_CONFIG_DEFINE(whisker_config_desc, "Whisker");
USBD_CONFIGURATION_DEFINE(whisker_config, 0, USB_MAX_POWER, &whisker_config_desc);

static void enter_bootloader(struct k_work *work)
{
	ARG_UNUSED(work);

	(void)usbd_disable(&whisker_usbd);
	NRF_POWER->GPREGRET = BOOTLOADER_MAGIC_UF2;
	sys_reboot(SYS_REBOOT_WARM);
}

static K_WORK_DELAYABLE_DEFINE(bootloader_work, enter_bootloader);

static void check_bootloader_request(const struct device *port)
{
	uint32_t baud = 0;
	uint32_t dtr = 0;

	if (uart_line_ctrl_get(port, UART_LINE_CTRL_BAUD_RATE, &baud) ||
	    uart_line_ctrl_get(port, UART_LINE_CTRL_DTR, &dtr)) {
		return;
	}
	if (baud == BOOTLOADER_BAUD && !dtr) {
		k_work_schedule(&bootloader_work, BOOTLOADER_DELAY);
	}
}

static void on_usb_message(struct usbd_context *const ctx, const struct usbd_msg *msg)
{
	int err = 0;

	switch (msg->type) {
	case USBD_MSG_VBUS_READY:
		err = usbd_enable(ctx);
		break;
	case USBD_MSG_VBUS_REMOVED:
		/* Also releases the crystal, which would drain the battery. */
		err = usbd_disable(ctx);
		break;
	case USBD_MSG_CDC_ACM_LINE_CODING:
	case USBD_MSG_CDC_ACM_CONTROL_LINE_STATE:
		check_bootloader_request(msg->dev);
		break;
	default:
		break;
	}

	if (err) {
		LOG_ERR("USB not switched (err %d)", err);
	}
}

void usb_window_reset_once(void)
{
	if (NRF_POWER->GPREGRET2 == ALREADY_RESET_MAGIC) {
		NRF_POWER->GPREGRET2 = 0;
		return;
	}
	/*
	 * A new image on trial must confirm itself before any reset, or MCUboot
	 * goes back to the old one. main() calls this again once it has.
	 */
	if (IS_ENABLED(CONFIG_MCUBOOT_IMG_MANAGER) && !boot_is_img_confirmed()) {
		return;
	}
	if (!nrf_power_usbregstatus_vbusdet_get(NRF_POWER)) {
		return;
	}

	NRF_POWER->GPREGRET2 = ALREADY_RESET_MAGIC;
	if (NRF_POWER->GPREGRET2 != ALREADY_RESET_MAGIC) {
		return;
	}
	NRF_POWER->GPREGRET = BOOTLOADER_MAGIC_SKIP;
	sys_reboot(SYS_REBOOT_WARM);
}

int usb_window_init(void)
{
	int err;

	err = usbd_add_descriptor(&whisker_usbd, &whisker_lang);
	err = err ?: usbd_add_descriptor(&whisker_usbd, &whisker_mfr);
	err = err ?: usbd_add_descriptor(&whisker_usbd, &whisker_product);
	err = err ?: usbd_add_descriptor(&whisker_usbd, &whisker_serial);
	err = err ?: usbd_add_configuration(&whisker_usbd, USBD_SPEED_FS, &whisker_config);
	err = err ?: usbd_register_all_classes(&whisker_usbd, USBD_SPEED_FS, 1, NULL);
	err = err ?: usbd_msg_register_cb(&whisker_usbd, on_usb_message);

	/* The stack then reports USB power, also if it is already present. */
	return err ?: usbd_init(&whisker_usbd);
}
