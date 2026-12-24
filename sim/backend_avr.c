/*
 * backend_avr.c - confirm backend. Runs the real ATmega328P machine code in
 * simavr, wired to the same simulated world as the fast backend.
 *
 * The world advances from a simavr cycle timer every dt * F_CPU cycles. Sensor
 * codes go in as millivolts on ADC0 and as levels on port D. Pin changes on
 * port B and bytes from USART0 come back out.
 */
#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "avr_adc.h"
#include "avr_ioport.h"
#include "avr_uart.h"
#include "qfsim.h"
#include "sim_avr.h"
#include "sim_hex.h"
#include "sim_time.h"

#define F_CPU_HZ 16000000UL
#define SUPPLY_MV 5000UL
#define PIN_DIN0 2

static uint8_t *image;      /* flash contents of the loaded firmware */
static uint32_t image_size;
static uint32_t image_base;
static char     image_path[1024];

static avr_t  *A;
static bool    world_running;
static avr_cycle_count_t dt_cycles;

/* simavr's own messages: keep errors, drop chatter */
static void logger(avr_t *avr, const int level, const char *format, va_list ap)
{
    (void)avr;
    if (level > LOG_NONE && level <= LOG_ERROR) { vfprintf(stderr, format, ap); }
}

/* do not wait in real time while the chip sleeps */
static void no_wait(avr_t *avr, avr_cycle_count_t how_long)
{
    (void)avr;
    (void)how_long;
}

static void drive_inputs(void)
{
    /* smallest whole millivolt value that converts back to exactly `code` */
    const uint32_t code = world_adc(qf_w, 0U);
    const uint32_t mv = (code * SUPPLY_MV + 1022UL) / 1023UL;

    avr_raise_irq(avr_io_getirq(A, AVR_IOCTL_ADC_GETIRQ, ADC_IRQ_ADC0), mv);
    avr_raise_irq(avr_io_getirq(A, AVR_IOCTL_IOPORT_GETIRQ('D'), PIN_DIN0), world_input(qf_w, PIN_DIN0) ? 1U : 0U);
}

static avr_cycle_count_t on_world_step(avr_t *avr, avr_cycle_count_t when, void *param)
{
    (void)avr;
    (void)param;
    if (!world_step(qf_w)) {
        world_running = false;
        return 0;
    }
    drive_inputs();
    return when + dt_cycles;
}

static void on_pin(struct avr_irq_t *irq, uint32_t value, void *param)
{
    (void)irq;
    world_output(qf_w, (uint8_t)(uintptr_t)param, value != 0U);
}

static void on_uart(struct avr_irq_t *irq, uint32_t value, void *param)
{
    (void)irq;
    (void)param;
    world_uart(qf_w, (uint8_t)value);
}

int32_t qf_load_hex(const char *path)
{
    if (image != NULL && strcmp(path, image_path) == 0) { return 0; }
    free(image);
    image = read_ihex_file(path, &image_size, &image_base);
    if (image == NULL) { return -1; }
    snprintf(image_path, sizeof image_path, "%s", path);
    return 0;
}

int32_t qf_run(const qf_config *cfg, qf_result *res, float *trace, int32_t max_rows)
{
    if (image == NULL) { return -1; }
    avr_global_logger_set(logger);

    A = avr_make_mcu_by_name("atmega328p");
    if (A == NULL) { return -1; }
    avr_init(A);
    A->frequency = F_CPU_HZ;
    A->vcc = A->avcc = A->aref = SUPPLY_MV;
    A->sleep = no_wait;
    A->log = LOG_ERROR;
    avr_loadcode(A, image, image_size, image_base);
    A->codeend = image_base + image_size;
    A->pc = image_base;

    qf_world *w = world_open(cfg, res, trace, max_rows);
    if (w == NULL) {
        avr_terminate(A);
        free(A);
        return -1;
    }

    uint32_t flags = 0;
    avr_ioctl(A, AVR_IOCTL_UART_GET_FLAGS('0'), &flags);
    flags &= ~(uint32_t)(AVR_UART_FLAG_STDIO | AVR_UART_FLAG_POLL_SLEEP);
    avr_ioctl(A, AVR_IOCTL_UART_SET_FLAGS('0'), &flags);
    for (uintptr_t pin = 0; pin < 3; pin++) {
        avr_irq_register_notify(avr_io_getirq(A, AVR_IOCTL_IOPORT_GETIRQ('B'), (int)pin), on_pin, (void *)pin);
    }
    avr_irq_register_notify(avr_io_getirq(A, AVR_IOCTL_UART_GETIRQ('0'), UART_IRQ_OUTPUT), on_uart, NULL);

    dt_cycles = (avr_cycle_count_t)(cfg->dt_s * (double)F_CPU_HZ + 0.5);
    world_running = world_step(w);
    drive_inputs();
    avr_cycle_timer_register(A, dt_cycles, on_world_step, NULL);

    int32_t rc = 0;
    avr_cycle_count_t last = A->cycle;
    while (world_running) {
        const int state = avr_run(A);
        if (state == cpu_Crashed || state == cpu_Done) {
            fprintf(stderr, "simavr stopped: state %d, pc 0x%04x\n", state, (unsigned)A->pc);
            rc = -2;
            break;
        }
        if (A->cycle < last) {
            /* the watchdog reset the chip; simavr also cleared our timer */
            world_watchdog_reset(w);
            avr_cycle_timer_register(A, dt_cycles, on_world_step, NULL);
            drive_inputs();
        }
        last = A->cycle;
    }
    world_close(w);
    avr_terminate(A);
    free(A);
    A = NULL;
    return rc;
}
