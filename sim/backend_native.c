/*
 * backend_native.c - fast backend. The firmware is compiled for the host and
 * its interrupts are called directly, in the order the hardware would raise
 * them: timer tick, ADC complete, then the main loop.
 */
#include <string.h>

#include "../firmware/hal.h"
#include "../firmware/kernel.h"
#include "qfsim.h"

#define WATCHDOG_MS 2000U

static struct {
    uint32_t ms;
    uint32_t last_kick_ms;
    uint16_t adc_result;
    uint8_t  adc_channel;
    bool     adc_busy;
} H;

void hal_init(void) { memset(&H, 0, sizeof H); }
void adc_start(uint8_t channel)
{
    H.adc_channel = channel;
    H.adc_busy = true;
}
uint16_t adc_read(void) { return H.adc_result; }
void     gpio_write(uint8_t pin, bool level) { world_output(qf_w, pin, level); }
bool     gpio_read(uint8_t pin) { return world_input(qf_w, pin); }
void     uart_send(uint8_t byte) { world_uart(qf_w, byte); }
uint32_t millis(void) { return H.ms; }
void     watchdog_kick(void) { H.last_kick_ms = H.ms; }
uint8_t  hal_irq_save(void) { return 0U; }
void     hal_irq_restore(uint8_t state) { (void)state; }

static void one_tick(void)
{
    H.ms += (uint32_t)FW_TICK_MS;
    fw_tick_isr();
    if (H.adc_busy) {
        H.adc_busy = false;
        H.adc_result = world_adc(qf_w, H.adc_channel);
        fw_adc_isr();
    }
    fw_loop();
    if (H.ms - H.last_kick_ms > WATCHDOG_MS) {
        world_watchdog_reset(qf_w);
        hal_init();
        fw_init();
    }
}

int32_t qf_run(const qf_config *cfg, qf_result *res, float *trace, int32_t max_rows)
{
    qf_world *w = world_open(cfg, res, trace, max_rows);
    if (w == NULL) { return -1; }

    const int32_t ticks_per_step = (int32_t)(cfg->dt_s * 1000.0 / (double)FW_TICK_MS + 0.5);
    bool first = true;

    while (world_step(w)) {
        int32_t k = 0;
        if (first) { /* power-on: the first tick comes one period later */
            first = false;
            hal_init();
            fw_init();
            k = 1;
        }
        for (; k < ticks_per_step; k++) { one_tick(); }
    }
    world_close(w);
    return 0;
}
