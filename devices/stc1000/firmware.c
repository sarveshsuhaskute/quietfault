/*
 * STC-1000+ thermostat: runs the original open-source firmware on our HAL.
 * SPDX-License-Identifier: GPL-3.0-or-later (it includes GPL code, see
 * third_party/README.md)
 *
 * The original was written for a PIC16F1828. This file gives it the registers
 * it expects as plain variables and connects them to our HAL:
 *
 *   TMR4IF (60 ms timer)  set once per control step
 *   ADRESH, ADRESL        thermistor code, computed from our linear probe
 *   LATA4, LATA5, LATA0   cooling relay, heating relay, piezo alarm
 *   EEPROM                the original factory settings (20.0 deg C, +-0.5)
 *
 * The original main loop never returns. It ends every turn with ClrWdt(), so
 * that is where control goes back to hal_idle(): the chip sleeps, or the
 * simulator moves on. If a QuietFault guard trips, app_control() is no longer
 * called, the timer flag stays clear and the original loop simply idles.
 */
#include "../../firmware/kernel.h"

#include <string.h>

#include "../../firmware/hal.h"

#define COOLING 0U
#define HEATING 1U
#define ST_COOLING ST_ACTIVE
#define ST_HEATING ((uint8_t)3)
#define ST_ALARM   ((uint8_t)4)

/* ------------------------------------------------ PIC registers */
typedef unsigned char reg_t;
static struct {
    reg_t lata0, lata4, lata5, tmr4if, tmr6if, tmr4on, adgo, eeadrl, eedatl, adresh, adresl, tmr1ge, rx9, busy;
} P;
static reg_t pic_sink; /* registers that do not matter here */
static reg_t eeprom[256];

/* a conversion or a write is finished as soon as somebody looks */
static reg_t *pic_ready(void)
{
    P.busy = 0U;
    return &P.busy;
}
static reg_t *pic_eedata(void)
{
    P.eedatl = eeprom[P.eeadrl];
    return &P.eedatl;
}
static void pic_idle(void);

#define LATA0 P.lata0
#define LATA4 P.lata4
#define LATA5 P.lata5
#define TMR4IF P.tmr4if
#define TMR6IF P.tmr6if
#define TMR4ON P.tmr4on
#define TMR1GE P.tmr1ge
#define RX9 P.rx9
#define ADGO (*pic_ready())
#define WR (*pic_ready())
#define EEADRL P.eeadrl
#define EEDATL (*pic_eedata())
#define ADRESH P.adresh
#define ADRESL P.adresl
#define CFGS pic_sink
#define EEPGD pic_sink
#define RD pic_sink
#define WREN pic_sink
#define GIE pic_sink
#define EECON2 pic_sink
#define EEIF pic_sink
#define ADON pic_sink
#define ADCON0 pic_sink
#define ADCS0 pic_sink
#define ADFM pic_sink
#define OSCCON pic_sink
#define TRISA pic_sink
#define TRISB pic_sink
#define TRISC pic_sink
#define LATA pic_sink
#define LATB pic_sink
#define LATC pic_sink
#define ANSELA pic_sink
#define ANSELC pic_sink
#define T2CON pic_sink
#define T4CON pic_sink
#define T6CON pic_sink
#define PR2 pic_sink
#define PR4 pic_sink
#define PR6 pic_sink
#define TMR2IE pic_sink
#define TMR2IF pic_sink
#define INTCON pic_sink
#define _ANSA1 0x02
#define _ANSA2 0x04
#define _CHS0 0x04
#define _CHS1 0x08
#define _ADON 0x01
#define _CONFIG1
#define _CONFIG2

/* SDCC keywords */
#define __at
#define __code
#define __naked
#define __interrupt(n)
#define __asm
#define __endasm
#define CLRWDT pic_idle();
#define main stc_main

/* int has 16 bits on the PIC and on the AVR; make it so on the host too */
#define int short

#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-function"
#pragma GCC diagnostic ignored "-Wunused-variable"
#pragma GCC diagnostic ignored "-Wunused-but-set-variable"
#pragma GCC diagnostic ignored "-Wstrict-prototypes"
#pragma GCC diagnostic ignored "-Wsign-compare"
#pragma GCC diagnostic ignored "-Wpedantic"
#include "third_party/page0.c"
#undef __at
#define __at(address)
#include "third_party/eepromdata.c"
#pragma GCC diagnostic pop
#undef int
#undef main

void button_menu_fsm(void) {} /* nobody presses a button */

/* ------------------------------------------------ connection to the kernel */

static uint16_t thermistor_code(uint16_t code, int32_t value)
{
    /* Our probe is linear, the original expects its NTC thermistor. Look up
     * the code this thermistor would give at the same temperature. */
    int16_t  t = (int16_t)(value / 10); /* the table is in tenths of a degree */
    uint8_t  i = 1U;

    if (code <= 5U) { return 0U; }       /* broken wire */
    if (code >= 1018U) { return 1023U; } /* short circuit */
    if (t < ad_lookup[1]) { t = ad_lookup[1]; }
    while ((i < 30U) && (t >= ad_lookup[i + 1U])) { i++; }
    const int32_t span = (int32_t)ad_lookup[i + 1U] - ad_lookup[i];
    const int32_t part = (((int32_t)t - ad_lookup[i]) * 32L + (span / 2L)) / span;
    return (uint16_t)((32L * i) + part);
}

void app_init(void)
{
    /* power-on state of the original's variables, so every run starts fresh */
    (void)memset(&P, 0, sizeof P);
    state_flags.raw = 0U;
    temperature = 0;
    cooling_delay = 60U;
    heating_delay = 60U;
    led_e.raw = 0xffU;
    led_10.raw = led_1.raw = led_01.raw = 0U;
    for (uint8_t i = 0U; i < (uint8_t)(sizeof eedata / sizeof eedata[0]); i++) {
        eeprom[2U * i] = (reg_t)((uint16_t)eedata[i] & 0xffU);
        eeprom[(2U * i) + 1U] = (reg_t)((uint16_t)eedata[i] >> 8);
    }
    eeprom[2U * EEADR_POWER_ON] = 1U;
    TMR1GE = 1U; /* menu idle */
    fw_set_state(ST_IDLE);
}

void app_control(const fw_input_t *in)
{
    const uint16_t code = thermistor_code(in->code, in->value);

    ADRESH = (reg_t)(code >> 8);
    ADRESL = (reg_t)(code & 0xffU);
    TMR4IF = 1U;
}

static void pic_idle(void)
{
    if (fw_state() != ST_SAFE) {
        fw_set_actuator(COOLING, LATA4 != 0U);
        fw_set_actuator(HEATING, LATA5 != 0U);
        gpio_write(PIN_ALARM, LATA0 != 0U);
        fw_set_state((LATA0 != 0U) ? ST_ALARM : ((LATA4 != 0U) ? ST_COOLING : ((LATA5 != 0U) ? ST_HEATING : ST_IDLE)));
    }
    hal_idle();
}

void app_main(void) { stc_main(); }

bool app_sensors_disagree(const fw_input_t *in)
{
    (void)in; /* only one probe */
    return false;
}

bool app_response_excused(const fw_input_t *in)
{
    (void)in;
    return false;
}
