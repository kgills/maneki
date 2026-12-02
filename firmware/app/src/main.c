#include <zephyr/kernel.h>
#include <zephyr/sys/printk.h>

#include <app_version.h>

int main(void)
{
	printk("Whisker %s\n", APP_VERSION_STRING);

	return 0;
}
