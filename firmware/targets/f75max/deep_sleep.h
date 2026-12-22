// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <stdbool.h>
#include <stdint.h>

void f75_deep_sleep_command(uint8_t operation, bool usb_present, uint32_t now, uint32_t out[6]);
bool f75_deep_sleep_ready(uint32_t now, uint32_t last_input, bool usb_present, bool allowed);
bool f75_deep_sleep_cycle(uint32_t now, bool radio_idle, uint32_t focus_remaining_ms);
