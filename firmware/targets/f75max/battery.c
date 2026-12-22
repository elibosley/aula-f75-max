// SPDX-License-Identifier: GPL-2.0-or-later
#include QMK_KEYBOARD_H
#include "battery.h"
#include "f75_core.h"

/* Stock 0x7c34 / 0x13278..0x1356c: gauge at 7-bit address 0x63,
 * A14 clock and A15 data. Voltage is at 2/3 and SOC at 4/5. */
static uint8_t sample[4],phase,percent;
static uint16_t measured_soc,voltage;
static bool valid;
static uint32_t next_sample,last_good,successes,failures;
static bool charge_started,charge_raw,charge_stable,charge_valid;
static uint32_t charge_changed;
static void delay(void){wait_us(5);}
static void data(bool high){
    /* MODE is shared with the row ISR's A4..A7 updates. Protect only this
     * register change, never the I2C transaction or its settling delays. */
    bool enabled=(NVIC->ISER[0]&(1u<<CT16B3_IRQn))!=0;
    NVIC_DisableIRQ(CT16B3_IRQn);__DSB();__ISB();
    if(high)gpio_set_pin_input_high(A15);
    else {gpio_write_pin_low(A15);gpio_set_pin_output(A15);}
    if(enabled)NVIC_EnableIRQ(CT16B3_IRQn);
}
static void clock(bool high){gpio_write_pin(A14,high);delay();}
static void start(void){data(true);clock(true);data(false);delay();clock(false);}
static void stop(void){data(false);clock(true);data(true);delay();}
static bool send(uint8_t value){
    for(unsigned i=0;i<8;++i){data((value&0x80)!=0);delay();clock(true);clock(false);value<<=1;}
    data(true);clock(true);bool ack=!gpio_read_pin(A15);clock(false);return ack;
}
static uint8_t receive(void){
    uint8_t value=0;data(true);
    for(unsigned i=0;i<8;++i){clock(true);value=(value<<1)|!!gpio_read_pin(A15);clock(false);}
    /* One-byte read, NACK, then STOP. */
    data(true);clock(true);clock(false);return value;
}
bool f75_battery_read_register(uint8_t reg,uint8_t *value){
    start();bool ok=send(0xc6)&&send(reg);
    if(ok){start();ok=send(0xc7);if(ok)*value=receive();}
    stop();return ok;
}

#if F75_MODEL_ID == 0
enum {
    CW2017_CONFIG = 0x08,
    CW2017_SOC_ALERT = 0x0b,
    CW2017_PROFILE_START = 0x10,
    CW2017_PROFILE_UPDATED = 0x80,
    CW2017_SLEEP = 0xf0,
    CW2017_RESTART = 0x30,
    CW2017_ACTIVE = 0x00,
    CW2017_WAKE_DELAY_MS = 20,
};

/* Stock AULA F75 Max application a7d45875, initialized RAM at 0x20000224.
 * The factory routine at 0x79ee installs this profile when the gauge loses it. */
static const uint8_t factory_gauge_profile[] = {
    0x32, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x9e, 0xbb,
    0xca, 0xae, 0xa2, 0xaa, 0xbd, 0x9e, 0x93, 0xff, 0xff, 0xff,
    0xff, 0xbc, 0x83, 0x57, 0x4b, 0x43, 0x37, 0xc0, 0x90, 0xd0,
    0xd4, 0xc3, 0xbc, 0xb8, 0xb3, 0xb0, 0xa9, 0xa6, 0xab, 0xb7,
    0xa3, 0x8c, 0x83, 0x78, 0x6c, 0x65, 0x5d, 0x56, 0x5c, 0x6b,
    0x81, 0x8d, 0x9e, 0x4d, 0x54, 0x69, 0x00, 0x00, 0x90, 0x02,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x64, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0xa2,
};

static enum {
    GAUGE_RECOVERY_IDLE,
    GAUGE_CHECK_PROFILE,
    GAUGE_WRITE_PROFILE,
    GAUGE_MARK_PROFILE,
    GAUGE_CLEAR_SLEEP,
    GAUGE_START_MEASURING,
} recovery_step;
static uint8_t profile_offset;
static bool profile_matches;

static bool write_gauge_register(uint8_t reg, uint8_t value) {
    start();
    bool acknowledged = send(0xc6) && send(reg) && send(value);
    stop();
    return acknowledged;
}

static void begin_gauge_recovery(uint32_t now) {
    uint8_t config, alert;
    if (!f75_battery_read_register(CW2017_CONFIG, &config) ||
        (config != CW2017_SLEEP && config != CW2017_RESTART && config != CW2017_ACTIVE) ||
        !f75_battery_read_register(CW2017_SOC_ALERT, &alert)) return;

    if (!(alert & CW2017_PROFILE_UPDATED)) {
        profile_offset = 0;
        profile_matches = true;
        recovery_step = GAUGE_CHECK_PROFILE;
        next_sample = now;
    } else if (config == CW2017_SLEEP) {
        recovery_step = GAUGE_CLEAR_SLEEP;
        next_sample = now;
    } else if (config == CW2017_RESTART) {
        recovery_step = GAUGE_START_MEASURING;
        next_sample = now + CW2017_WAKE_DELAY_MS;
    }
}

/* Check one profile byte per main-loop pass so recovery can run while typing.
 * Preserve an existing profile and resume a partially restored factory one. */
static void recover_gauge(uint32_t now) {
    uint8_t value;
    uint8_t reg = CW2017_PROFILE_START + profile_offset;
    switch (recovery_step) {
        case GAUGE_CHECK_PROFILE:
            if (!f75_battery_read_register(reg, &value)) break;
            if (value != factory_gauge_profile[profile_offset]) {
                if (value != 0) break;
                profile_matches = false;
            }
            if (++profile_offset == sizeof(factory_gauge_profile)) {
                if (!write_gauge_register(CW2017_CONFIG, CW2017_SLEEP)) break;
                profile_offset = 0;
                recovery_step = profile_matches ? GAUGE_MARK_PROFILE : GAUGE_WRITE_PROFILE;
                next_sample = now + CW2017_WAKE_DELAY_MS;
            }
            return;
        case GAUGE_WRITE_PROFILE:
            if (!f75_battery_read_register(reg, &value)) break;
            if (value != factory_gauge_profile[profile_offset]) {
                if (!write_gauge_register(reg, factory_gauge_profile[profile_offset]) ||
                    !f75_battery_read_register(reg, &value) ||
                    value != factory_gauge_profile[profile_offset]) break;
            }
            if (++profile_offset == sizeof(factory_gauge_profile)) recovery_step = GAUGE_MARK_PROFILE;
            return;
        case GAUGE_MARK_PROFILE:
            if (!f75_battery_read_register(CW2017_SOC_ALERT, &value) ||
                !write_gauge_register(CW2017_SOC_ALERT, value | CW2017_PROFILE_UPDATED) ||
                !f75_battery_read_register(CW2017_SOC_ALERT, &value) ||
                !(value & CW2017_PROFILE_UPDATED)) break;
            recovery_step = GAUGE_CLEAR_SLEEP;
            return;
        case GAUGE_CLEAR_SLEEP:
            if (!write_gauge_register(CW2017_CONFIG, CW2017_RESTART)) break;
            recovery_step = GAUGE_START_MEASURING;
            next_sample = now + CW2017_WAKE_DELAY_MS;
            return;
        case GAUGE_START_MEASURING:
            if (!write_gauge_register(CW2017_CONFIG, CW2017_ACTIVE)) break;
            recovery_step = GAUGE_RECOVERY_IDLE;
            next_sample = now + 5000u;
            return;
        case GAUGE_RECOVERY_IDLE:
            return;
    }
    ++failures;
    recovery_step = GAUGE_RECOVERY_IDLE;
    next_sample = now + 5000u;
}
#endif

#ifdef F75_DEEP_SLEEP_QUALIFICATION
__attribute__((section(".f75_power_text"), noinline))
#endif
void f75_battery_task(uint32_t now){
    /* Supplier 0x7e50 sets GPIOB MODE=0 and CFG1=0x82: B17 is an
     * input with its pull-up enabled. QMK leaves this pad without a pull-up;
     * an undriven low level then falsely looks like charging. Configure only
     * B17 before sampling. This does not configure the charger.
     * Supplier 0x2184 debounces active-low B17 into 0x20000059, used by the
     * Home painter for the lightning-bolt battery icon. */
    if(!charge_started)gpio_set_pin_input_high(B17);
    bool incoming=!gpio_read_pin(B17);
    if(!charge_started||incoming!=charge_raw){
        charge_started=true;charge_raw=incoming;charge_changed=now;
    }
    if(now-charge_changed>=50u){charge_stable=charge_raw;charge_valid=true;}
    if(valid&&now-last_good>=30000u)valid=false;
    if(!phase&&(int32_t)(now-next_sample)<0)return;
#if F75_MODEL_ID == 0
    if (recovery_step != GAUGE_RECOVERY_IDLE) {
        recover_gauge(now);
        return;
    }
#endif
    if(!f75_battery_read_register(2+phase,&sample[phase])){
        ++failures;phase=0;next_sample=now+5000u;return;
    }
    if(++phase<4)return;
    phase=0;next_sample=now+5000u;
    unsigned raw_voltage=((unsigned)sample[0]<<8)|sample[1];
    unsigned raw_soc=((unsigned)sample[2]<<8)|sample[3];
    unsigned mv=raw_voltage*5u/16u;
    if (mv < 2800u || mv > 4500u || raw_soc > 25600u) {
        ++failures;
#if F75_MODEL_ID == 0
        begin_gauge_recovery(now);
#endif
        return;
    }
    /* Preserve the supplier's conversion at 0x7bc2: raw SOC * 100 / 24576. */
    unsigned value=raw_soc*100u/24576u;
    percent=value>100u?100u:value;measured_soc=raw_soc;voltage=mv;last_good=now;valid=true;++successes;
}
bool f75_battery_percent(uint8_t *out){if(valid)*out=percent;return valid;}
bool f75_battery_raw_soc(uint16_t *out){if(valid)*out=measured_soc;return valid;}
bool f75_battery_charging(bool *out){if(charge_valid)*out=charge_stable;return charge_valid;}
void f75_battery_diagnostics(uint32_t out[6]){
    out[0]=valid;out[1]=valid?percent:255u;out[2]=voltage;
    out[3]=successes;out[4]=failures;out[5]=last_good;
}
