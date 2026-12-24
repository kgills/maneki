cmake_minimum_required(VERSION 3.20.0)

find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(whisker)

target_sources(app PRIVATE
  src/main.c
  src/readings.c
  ../lib/bthome/bthome.c
)
target_sources_ifdef(CONFIG_WHISKER_USB_WINDOW app PRIVATE src/usb_window.c)
target_sources_ifdef(CONFIG_WHISKER_CONNECT_SLOT app PRIVATE src/slot.c)
target_sources_ifdef(CONFIG_WHISKER_PAIRING app PRIVATE src/pairing.c src/usb_command.c)
target_sources_ifdef(CONFIG_WHISKER_POWER_CONTROL app PRIVATE
  src/power_control.c
  ../lib/power_policy/power_policy.c
)
target_sources_ifdef(CONFIG_WHISKER_LIGHT app PRIVATE
  src/light.c
  ../lib/light_policy/light_policy.c
)
target_include_directories(app PRIVATE ../lib/bthome ../lib/power_policy ../lib/light_policy)
