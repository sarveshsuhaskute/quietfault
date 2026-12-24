/* Runs probe.hex in simavr, injects voltages on ADC0 and prints PB0. */
#include <stdio.h>
#include <stdlib.h>

#include "avr_adc.h"
#include "avr_ioport.h"
#include "sim_avr.h"
#include "sim_hex.h"

static int pin;
static void on_pin(struct avr_irq_t *irq, uint32_t value, void *param)
{
    (void)irq;
    (void)param;
    pin = (int)value;
}

int main(int argc, char **argv)
{
    uint32_t size, base;
    uint8_t *code = argc > 1 ? read_ihex_file(argv[1], &size, &base) : NULL;
    avr_t *avr = avr_make_mcu_by_name("atmega328p");
    if (code == NULL || avr == NULL) { return 1; }
    avr_init(avr);
    avr->frequency = 16000000;
    avr->vcc = avr->avcc = avr->aref = 5000;
    avr_loadcode(avr, code, size, base);
    avr->codeend = base + size;
    avr_irq_register_notify(avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ('B'), 0), on_pin, NULL);
    for (int k = 2; k < argc; k++) {
        avr_raise_irq(avr_io_getirq(avr, AVR_IOCTL_ADC_GETIRQ, 0), (uint32_t)atoi(argv[k]));
        const avr_cycle_count_t end = avr->cycle + 16000; /* 1 ms */
        while (avr->cycle < end) { avr_run(avr); }
        printf("%s mV -> PB0 = %d\n", argv[k], pin);
    }
    return 0;
}
