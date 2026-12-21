// SPDX-License-Identifier: GPL-2.0-or-later
#include QMK_KEYBOARD_H
#include "deep_sleep.h"
#include "rgb.h"

/* Keep the qualification code clear of the settings pages and recovery. */
#define DEEP_CODE __attribute__((section(".f75_power_text"), noinline))

enum {
    DEEP_TEST_DISARMED, DEEP_TEST_CLOCK, DEEP_TEST_ARMED, DEEP_TEST_RUNNING,
    DEEP_TEST_WOKE, DEEP_TEST_CABLE, DEEP_TEST_EXPIRED, DEEP_TEST_CLOCK_ERROR,
    DEEP_TEST_WAKE_UNCERTAIN,
};
enum {
    WAKE_RTC = 1u << 0, WAKE_KEY = 1u << 1, WAKE_ENCODER = 1u << 2,
    WAKE_SELECTOR = 1u << 3, WAKE_RADIO = 1u << 4,
    RTC_AHB_CLOCK = 1u << 23,
    WAKE_IRQS = (1u << P0_IRQn) | (1u << P1_IRQn) | (1u << P3_IRQn) | (1u << RTC_IRQn),
    SCAN_IRQS = (1u << CT16B3_IRQn) | (1u << CT16B4_IRQn),
};

/* Verified by executing both factory deep-sleep paths. The encoder and UART
 * are additional sources for the custom image. UART wake is only a hint:
 * its first byte can arrive before the peripheral clocks are running. */
static const uint32_t wake_a = 0xc040cu;
static const uint32_t wake_b = 0x8c044u;
static const uint32_t wake_d = 0x80000u;
static const uint32_t drives_a = 0xf0u;
static const uint32_t drives_c = 0x43ffu;

struct deep_trial {
    uint32_t state, armed_at, unplugged_at, visits, last_wake, wake_sources;
    uint32_t rtc_hz, resume_at, fractional_ticks;
    uint32_t rtc_saved_reload, rtc_saved_source, saved_timer_ms;
    bool rtc_clock_was_enabled, rtc_owned, usb_absent;
};
static struct deep_trial *trial;

DEEP_CODE void platform_timer_save_value(uint32_t value) { if (trial) trial->saved_timer_ms = value; }
DEEP_CODE uint32_t platform_timer_restore_value(void) { return trial ? trial->saved_timer_ms : 0; }

static DEEP_CODE bool claim_rtc(void) {
    trial->rtc_clock_was_enabled = (SN_SYS1->AHBCLKEN & RTC_AHB_CLOCK) != 0;
    SN_SYS1->AHBCLKEN |= RTC_AHB_CLOCK;
    if (SN_RTC->CTRL || SN_RTC->IE) {
        if (!trial->rtc_clock_was_enabled) SN_SYS1->AHBCLKEN &= ~RTC_AHB_CLOCK;
        return false;
    }
    trial->rtc_saved_reload = SN_RTC->SECCNTV;
    trial->rtc_saved_source = SN_RTC->CLKS;
    trial->rtc_owned = true;
    return true;
}

static DEEP_CODE void release_rtc(void) {
    if (!trial->rtc_owned) return;
    SN_RTC->IE = 0;
    SN_RTC->CTRL = 0;
    SN_RTC->IC = 1;
    SN_RTC->CLKS = trial->rtc_saved_source;
    SN_RTC->SECCNTV = trial->rtc_saved_reload;
    if (!trial->rtc_clock_was_enabled) SN_SYS1->AHBCLKEN &= ~RTC_AHB_CLOCK;
    trial->rtc_owned = false;
}

static DEEP_CODE void start_rtc(uint32_t reload, bool interrupt) {
    SN_RTC->CTRL = 0;
    SN_RTC->CLKS = 0; /* internal low-speed oscillator */
    SN_RTC->SECCNTV = reload;
    SN_RTC->IC = 1;
    SN_RTC->IE = interrupt;
    SN_RTC->CTRL = 1;
}

static DEEP_CODE bool start_clock_check(uint32_t now) {
    /* Reserve one record and reuse it until reboot. */
    if (!trial) trial = chCoreAllocFromBase(sizeof(*trial), _Alignof(struct deep_trial), 0);
    if (!trial) return false;
    *trial = (struct deep_trial){.armed_at = now};
    if (claim_rtc()) {
        start_rtc(16000, false);
        trial->state = DEEP_TEST_CLOCK;
    } else {
        trial->state = DEEP_TEST_CLOCK_ERROR;
    }
    return true;
}

DEEP_CODE void f75_deep_sleep_command(uint8_t operation, bool usb_present, uint32_t now, uint32_t out[6]) {
    if (operation == 1 && usb_present &&
        (!trial || trial->state == DEEP_TEST_DISARMED || trial->state >= DEEP_TEST_WOKE)) {
        if (!start_clock_check(now)) {
            out[0] = DEEP_TEST_WAKE_UNCERTAIN;
            return;
        }
    } else if (operation == 2 && trial) {
        release_rtc();
        *trial = (struct deep_trial){0};
    }
    if (!trial) return;
    out[0] = trial->state;
    out[1] = trial->visits;
    out[2] = trial->last_wake;
    out[3] = trial->wake_sources;
    out[4] = trial->rtc_hz;
    out[5] = trial->saved_timer_ms;
}

DEEP_CODE bool f75_deep_sleep_ready(uint32_t now, uint32_t last_input, bool usb_present, bool allowed) {
#ifdef F75_DEEP_SLEEP_AUTOMATIC
    if (!trial && allowed && !usb_present && !start_clock_check(now)) return false;
#endif
    if (!trial) return false;
    if (trial->state == DEEP_TEST_CLOCK) {
        uint32_t elapsed = now - trial->armed_at;
        if (elapsed > 2100 || (SN_RTC->RIS && elapsed < 250)) {
            release_rtc();
            trial->state = DEEP_TEST_CLOCK_ERROR;
        } else if (SN_RTC->RIS) {
            trial->rtc_hz = 16000000u / elapsed;
            release_rtc();
            trial->state = DEEP_TEST_ARMED;
        }
    }
#ifdef F75_DEEP_SLEEP_AUTOMATIC
    if (trial->state < DEEP_TEST_ARMED || trial->state > DEEP_TEST_CABLE) return false;
#else
    if (trial->state != DEEP_TEST_ARMED && trial->state != DEEP_TEST_RUNNING) return false;
    if (now - trial->armed_at >= 90000) {
        trial->state = DEEP_TEST_EXPIRED;
        return false;
    }
#endif
    if (usb_present) {
        if (trial->usb_absent && trial->visits) trial->state = DEEP_TEST_CABLE;
        trial->usb_absent = false;
        return false;
    }
    if (!trial->usb_absent) {
        trial->usb_absent = true;
        trial->unplugged_at = now;
        trial->resume_at = now;
    }
    return allowed && now - trial->unplugged_at >= 3000 && now - last_input >= 1000;
}

/* PRIMASK keeps IRQ handlers from running until the fast clock and the
 * shared matrix pins are restored. An enabled pending IRQ still wakes WFI. */
static DEEP_CODE uint32_t deep_sleep_once(uint32_t reload, uint32_t *elapsed_ticks) {
    if ((NVIC->ISER[0] & WAKE_IRQS) || SN_GPIO0->IE || SN_GPIO1->IE ||
        SN_GPIO3->IE || !claim_rtc()) return 0;
    uint32_t saved_irqs = NVIC->ISER[0] & SCAN_IRQS;
    uint32_t mode_a = SN_GPIO0->MODE, mode_c = SN_GPIO2->MODE;
    uint32_t data_a = SN_GPIO0->DATA, data_c = SN_GPIO2->DATA;
    uint32_t is_a = SN_GPIO0->IS, is_b = SN_GPIO1->IS, is_d = SN_GPIO3->IS;
    uint32_t ibs_a = SN_GPIO0->IBS, ibs_b = SN_GPIO1->IBS, ibs_d = SN_GPIO3->IBS;
    uint32_t iev_a = SN_GPIO0->IEV, iev_b = SN_GPIO1->IEV, iev_d = SN_GPIO3->IEV;
    NVIC->ICER[0] = SCAN_IRQS;
    SN_GPIO0->BSET = drives_a;
    SN_GPIO2->BSET = drives_c;
    SN_GPIO0->MODE |= drives_a;
    SN_GPIO2->MODE |= drives_c;
    SN_GPIO0->IS &= ~wake_a;
    SN_GPIO1->IS &= ~wake_b;
    SN_GPIO3->IS &= ~wake_d;
    SN_GPIO0->IBS = (ibs_a & ~wake_a) | 0x40cu;
    SN_GPIO1->IBS = ibs_b & ~wake_b;
    SN_GPIO3->IBS = ibs_d & ~wake_d;
    SN_GPIO0->IEV &= ~wake_a;
    SN_GPIO1->IEV = (iev_b & ~wake_b) | 0x40u;
    SN_GPIO3->IEV &= ~wake_d;
    SN_GPIO0->IC = wake_a;
    SN_GPIO1->IC = wake_b;
    SN_GPIO3->IC = wake_d;
    NVIC->ICPR[0] = WAKE_IRQS;
    SN_GPIO0->IE = wake_a;
    SN_GPIO1->IE = wake_b;
    SN_GPIO3->IE = wake_d;
    start_rtc(reload, true);
    NVIC->ISER[0] = WAKE_IRQS;
    __DSB();

    /* Recheck the combined matrix after arming its edges. A key landing
     * during the transition must return to scanning without sleeping. */
    uint32_t reason = 0;
    if ((SN_GPIO0->DATA & 0xc0000u) || (SN_GPIO1->DATA & 0x8c000u) ||
        (SN_GPIO3->DATA & 0x80000u)) {
        reason = WAKE_KEY;
    } else if (SN_GPIO1->DATA & 4u) {
        reason = WAKE_SELECTOR; /* the active-low BT contact opened */
    } else if (!(NVIC->ISPR[0] & NVIC->ISER[0] & ~WAKE_IRQS)) {
        uint32_t clock_source = SN_SYS0->CLKCFG_b.SYSCLKST;
        SN_PMU->CTRL = 2;
        __DSB();
        __WFI();
        SN_PMU->CTRL = 0;
        __ISB();
        unsigned clock_wait = 0;
        while (SN_SYS0->CLKCFG_b.SYSCLKST != clock_source ||
               (clock_source == 4u && !SN_SYS0->CSST_b.PLLRDY)) {
            if (++clock_wait == 4096) NVIC_SystemReset();
        }
        ++trial->visits;
    }

    uint32_t gpio_a = SN_GPIO0->RIS, gpio_b = SN_GPIO1->RIS, gpio_d = SN_GPIO3->RIS;
    if ((gpio_a & 0xc0000u) || (gpio_b & 0x8c000u) || (gpio_d & 0x80000u)) reason |= WAKE_KEY;
    if (gpio_a & 0xcu) reason |= WAKE_ENCODER;
    if ((gpio_a & 0x400u) || (gpio_b & 4u)) reason |= WAKE_SELECTOR;
    if (gpio_b & 0x40u) reason |= WAKE_RADIO;
    if (SN_RTC->RIS) reason |= WAKE_RTC;
    *elapsed_ticks = reason & WAKE_RTC ? reload : SN_RTC->SECCNT;
    if (*elapsed_ticks > reload) *elapsed_ticks = reload;

    NVIC->ICER[0] = WAKE_IRQS;
    SN_GPIO0->IE = SN_GPIO1->IE = SN_GPIO3->IE = 0;
    SN_GPIO0->IC = wake_a;
    SN_GPIO1->IC = wake_b;
    SN_GPIO3->IC = wake_d;
    NVIC->ICPR[0] = WAKE_IRQS;
    SN_GPIO0->IS = is_a; SN_GPIO1->IS = is_b; SN_GPIO3->IS = is_d;
    SN_GPIO0->IBS = ibs_a; SN_GPIO1->IBS = ibs_b; SN_GPIO3->IBS = ibs_d;
    SN_GPIO0->IEV = iev_a; SN_GPIO1->IEV = iev_b; SN_GPIO3->IEV = iev_d;
    SN_GPIO0->BCLR = drives_a & ~data_a;
    SN_GPIO2->BCLR = drives_c & ~data_c;
    SN_GPIO0->MODE = mode_a;
    SN_GPIO2->MODE = mode_c;
    release_rtc();
    NVIC->ISER[0] = saved_irqs;
    return reason;
}

DEEP_CODE bool f75_deep_sleep_cycle(uint32_t now, bool radio_idle, uint32_t focus_remaining_ms) {
    if (!trial || !trial->rtc_hz || !radio_idle || (int32_t)(now - trial->resume_at) < 0) return false;
    trial->state = DEEP_TEST_RUNNING;
    f75_rgb_suspend(true);
    timer_save();
#ifdef F75_DEEP_SLEEP_AUTOMATIC
    /* Account for elapsed time before the 20-bit RTC reload wraps. A running
     * focus timer can request an earlier wake so its alert fires on time. */
    uint32_t reload = 0xfffffu;
    if (focus_remaining_ms && focus_remaining_ms < reload * 1000u / trial->rtc_hz)
        reload = (focus_remaining_ms * trial->rtc_hz + 999u) / 1000u;
#else
    (void)focus_remaining_ms;
    uint32_t reload = trial->rtc_hz / 2u;
#endif
    uint32_t ticks = 0;
    __disable_irq();
    trial->last_wake = deep_sleep_once(reload, &ticks);
    __enable_irq();
    uint32_t elapsed = ticks * 1000u + trial->fractional_ticks;
    trial->saved_timer_ms += elapsed / trial->rtc_hz;
    trial->fractional_ticks = elapsed % trial->rtc_hz;
    timer_restore();
    f75_rgb_suspend(false);
    trial->resume_at = timer_read32();
#ifndef F75_DEEP_SLEEP_AUTOMATIC
    trial->resume_at += 160u; /* The cable-wake trial gives USB time to enumerate. */
#endif
    trial->wake_sources |= trial->last_wake;
    if (trial->last_wake & ~WAKE_RTC) trial->state = DEEP_TEST_WOKE;
    else if (!trial->last_wake) trial->state = DEEP_TEST_WAKE_UNCERTAIN;
    return trial->state != DEEP_TEST_RUNNING;
}
