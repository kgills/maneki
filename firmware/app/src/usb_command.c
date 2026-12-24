#include "usb_command.h"

#include <errno.h>
#include <stdio.h>
#include <string.h>

#include <zephyr/device.h>
#include <zephyr/devicetree.h>
#include <zephyr/drivers/uart.h>
#include <zephyr/kernel.h>

#include "pairing.h"

/*
 * Commands run on a queue of their own. Making OOB data can wait for the
 * Bluetooth controller to make a new key, and the host handles the
 * controller's events on the system work queue: run there, the command
 * blocked that event, timed out, and left the Bluetooth stack stuck.
 */
#define COMMAND_STACK_SIZE 2048

K_THREAD_STACK_DEFINE(command_stack, COMMAND_STACK_SIZE);
static struct k_work_q command_queue;

static const struct device *const port = DEVICE_DT_GET(DT_NODELABEL(board_cdc_acm_uart));

/* Longer lines are dropped. */
static char line[32];
static size_t line_len;
static bool line_too_long;
static char command[sizeof(line)];

static void write_line(const char *text)
{
	for (const char *p = text; *p; p++) {
		uart_poll_out(port, *p);
	}
	uart_poll_out(port, '\r');
	uart_poll_out(port, '\n');
}

/* Outside the interrupt, and off the system work queue (see above). */
static void run_command(struct k_work *work)
{
	char reply[128];
	int err;

	ARG_UNUSED(work);

	if (strcmp(command, "oob") == 0) {
		err = pairing_oob_line(reply, sizeof(reply));
	} else {
		err = -ENOTSUP;
	}
	if (err) {
		snprintf(reply, sizeof(reply), "error %d", err);
	}
	write_line(reply);
}

static K_WORK_DEFINE(command_work, run_command);

static void end_line(void)
{
	if (line_len > 0 && !line_too_long && !k_work_busy_get(&command_work)) {
		memcpy(command, line, line_len);
		command[line_len] = '\0';
		k_work_submit_to_queue(&command_queue, &command_work);
	}
	line_len = 0;
	line_too_long = false;
}

static void on_uart(const struct device *dev, void *user_data)
{
	uint8_t byte;

	ARG_UNUSED(user_data);

	while (uart_irq_update(dev) && uart_irq_rx_ready(dev)) {
		while (uart_fifo_read(dev, &byte, 1) == 1) {
			if (byte == '\r' || byte == '\n') {
				end_line();
			} else if (line_len < sizeof(line) - 1) {
				line[line_len++] = byte;
			} else {
				line_too_long = true;
			}
		}
	}
}

int usb_command_init(void)
{
	int err;

	if (!device_is_ready(port)) {
		return -ENODEV;
	}
	k_work_queue_start(&command_queue, command_stack, K_THREAD_STACK_SIZEOF(command_stack),
			   K_LOWEST_APPLICATION_THREAD_PRIO, NULL);
	err = uart_irq_callback_set(port, on_uart);
	if (err) {
		return err;
	}
	uart_irq_rx_enable(port);

	return 0;
}
