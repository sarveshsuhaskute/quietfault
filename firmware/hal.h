/*
 * hal.h - the only door between the firmware and the hardware.
 *
 * Two files implement it: hal_avr.c (ATmega328P registers) and hal_native.c
 * (virtual time on the host). Firmware code must not touch anything else.
 */
#ifndef QF_HAL_H
#define QF_HAL_H

#include <stdbool.h>
#include <stdint.h>

/* Output pins (PORTB on the ATmega328P). */
#define PIN_ACT0  ((uint8_t)0) /* main actuator: pump, heater, compressor, valve */
#define PIN_ACT1  ((uint8_t)1) /* second actuator: fan */
#define PIN_ALARM ((uint8_t)2) /* alarm lamp and buzzer */

/* Input pins (PORTD on the ATmega328P). */
#define PIN_DIN0 ((uint8_t)2) /* float switch or door switch */

void     hal_init(void);
void     adc_start(uint8_t channel);       /* start one conversion           */
uint16_t adc_read(void);                   /* result of the last conversion  */
void     gpio_write(uint8_t pin, bool level);
bool     gpio_read(uint8_t pin);
void     uart_send(uint8_t byte);          /* queues the byte, never blocks  */
uint32_t millis(void);
void     watchdog_kick(void);

/* Critical section: save the interrupt state, disable, later restore. */
uint8_t hal_irq_save(void);
void    hal_irq_restore(uint8_t state);

/* One turn of the main loop: handle pending work, then sleep until the next
 * interrupt. Only for firmware that brings its own endless loop. */
void hal_idle(void);

/* Called by the HAL from interrupt context. Implemented in kernel.c. */
void fw_tick_isr(void);
void fw_adc_isr(void);

#endif
