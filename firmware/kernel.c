/* kernel.c - interrupts, sampling, main loop, warnings. See kernel.h. */
#include "kernel.h"

#include <string.h>

#include "guards.h"
#include "hal.h"

/* Sensor span in hundredths of a unit, passed from device.yaml.
 * The sensor is ratiometric: 10 % of the supply at the low end of its range
 * and 90 % at the high end, so a broken wire (0 % or 100 %) is visible. */
#ifndef FW_SENSOR_LO
#error "FW_SENSOR_LO must be defined by the build"
#endif
#ifndef FW_SENSOR_HI
#error "FW_SENSOR_HI must be defined by the build"
#endif

/* Shared with interrupts. Multi-byte fields are read in a critical section. */
typedef struct {
    uint32_t ticks;
    uint32_t sum;
    uint16_t min;
    uint16_t max;
    uint8_t  count;
    uint8_t  sample_div;
    bool     control_due;
    bool     overrun;
    /* filled by the ADC interrupt when a control step is due */
    uint32_t ready_sum;
    uint16_t ready_min;
    uint16_t ready_max;
} isr_shared_t;

typedef struct {
    uint32_t last_kick_tick;
    uint8_t  state;
    uint8_t  din_history;
    bool     din;
    bool     actuator[2];
    uint8_t  last_error;
} kernel_t;

static volatile isr_shared_t I;
static kernel_t K;

/* ------------------------------------------------------------------ */
/* interrupt side                                                      */
/* ------------------------------------------------------------------ */

void fw_tick_isr(void)
{
    I.ticks++;
    I.sample_div++;
    if (I.sample_div >= (uint8_t)FW_SAMPLE_TICKS) {
        I.sample_div = 0U;
        adc_start(0U);
    }
}

void fw_adc_isr(void)
{
    const uint16_t code = adc_read();

    if (I.count == 0U) {
        I.sum = 0U;
        I.min = code;
        I.max = code;
    } else {
        if (code < I.min) { I.min = code; }
        if (code > I.max) { I.max = code; }
    }
    I.sum += code;
    I.count++;

    if (I.count >= (uint8_t)FW_SAMPLES_PER_CONTROL) {
        if (I.control_due) {
            I.overrun = true; /* the main loop did not finish in time */
        }
        I.ready_sum = I.sum;
        I.ready_min = I.min;
        I.ready_max = I.max;
        I.count = 0U;
        I.control_due = true;
    }
}

/* ------------------------------------------------------------------ */
/* services                                                            */
/* ------------------------------------------------------------------ */

static void send_status(uint8_t state)
{
    uart_send((uint8_t)'S');
    uart_send((uint8_t)('0' + state));
    uart_send((uint8_t)'\n');
}

static void send_error(uint8_t code)
{
    uart_send((uint8_t)'E');
    uart_send((uint8_t)('0' + (code / 10U)));
    uart_send((uint8_t)('0' + (code % 10U)));
    uart_send((uint8_t)'\n');
}

void fw_set_state(uint8_t state)
{
    if (state != K.state) {
        K.state = state;
        send_status(state);
    }
}

uint8_t fw_state(void) { return K.state; }

void fw_set_actuator(uint8_t index, bool on)
{
    /* the safe state is latched: nothing may switch back on */
    const bool level = on && (K.state != ST_SAFE);

    if (index < 2U) {
        K.actuator[index] = level;
        gpio_write((index == 0U) ? PIN_ACT0 : PIN_ACT1, level);
    }
}

bool fw_actuator(uint8_t index) { return (index < 2U) && K.actuator[index]; }

void fw_warn(uint8_t code)
{
    if (code != K.last_error) { /* do not flood the line */
        K.last_error = code;
        gpio_write(PIN_ALARM, true);
        send_error(code);
    }
}

void fw_trip(uint8_t code)
{
    if (K.state != ST_SAFE) {
        fw_warn(code);
        fw_set_state(ST_SAFE);
        fw_set_actuator(0U, false);
        fw_set_actuator(1U, false);
    }
}

/* ------------------------------------------------------------------ */
/* main loop side                                                      */
/* ------------------------------------------------------------------ */

static int32_t code_to_value(uint32_t sum)
{
    /* value = LO + (HI - LO) * (code - 0.1 * 1023) / (0.8 * 1023),
     * done in integers with the full sum so that averaging adds resolution. */
    const int32_t n = (int32_t)FW_SAMPLES_PER_CONTROL;
    const int32_t num = ((int32_t)sum * 10L) - (1023L * n);

    return (int32_t)FW_SENSOR_LO +
           (((num / 4L) * (((int32_t)FW_SENSOR_HI - (int32_t)FW_SENSOR_LO) / 4L)) / ((8184L * n) / 16L));
}

static bool debounce(bool raw)
{
    /* the input must agree for 2 control steps before it is believed */
    K.din_history = (uint8_t)((uint8_t)(K.din_history << 1) | (raw ? 1U : 0U));
    if ((K.din_history & 0x03U) == 0x03U) { K.din = true; }
    if ((K.din_history & 0x03U) == 0x00U) { K.din = false; }
    return K.din;
}

void fw_init(void)
{
    const uint8_t irq = hal_irq_save();
    (void)memset((void *)&I, 0, sizeof I);
    hal_irq_restore(irq);
    (void)memset(&K, 0, sizeof K);

    guards_init();
    fw_set_actuator(0U, false);
    fw_set_actuator(1U, false);
    gpio_write(PIN_ALARM, false);
    send_status(ST_INIT);
    app_init();
}

bool fw_work_pending(void) { return I.control_due; }

void fw_loop(void)
{
    bool     due;
    bool     overrun;
    uint32_t sum;
    uint32_t ticks;
    fw_input_t in;

    /* take a consistent copy of everything the interrupts write */
    const uint8_t irq = hal_irq_save();
    due = I.control_due;
    overrun = I.overrun;
    sum = I.ready_sum;
    in.code_min = I.ready_min;
    in.code_max = I.ready_max;
    ticks = I.ticks;
    I.control_due = false;
    I.overrun = false;
    hal_irq_restore(irq);

    if (due) {
        in.now_ms = millis();
        in.code = (uint16_t)(sum / (uint32_t)FW_SAMPLES_PER_CONTROL);
        in.value = code_to_value(sum);
#ifdef QF_TEST_INT16_BUG
        /* Deliberate bug for the tests only: fits a 32-bit int on the host but
         * overflows the 16-bit int of the AVR. Shows that comparing the two
         * backends really finds such faults. */
        in.value += (((int)(in.code * 50U)) == ((int32_t)in.code * 50L)) ? 0L : 4000L;
#endif
        in.din = debounce(gpio_read(PIN_DIN0));

        if (overrun) { fw_trip(ERR_OVERRUN); }
        if (K.state != ST_SAFE) { guards_check(&in); }
        if (K.state != ST_SAFE) { app_control(&in); }
    }

    /* kick only if the timer interrupt is alive, not blindly */
    if (ticks != K.last_kick_tick) {
        K.last_kick_tick = ticks;
        watchdog_kick();
    }
}
