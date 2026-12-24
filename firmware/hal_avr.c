/*
 * hal_avr.c - HAL for the ATmega328P at 16 MHz.
 *
 * Timer1  CTC compare interrupt  -> system tick
 * ADC     conversion interrupt   -> sensor sample
 * USART0  data-register interrupt -> drains the transmit queue
 * WDT     resets the chip if the main loop stops
 */
#include <avr/interrupt.h>
#include <avr/io.h>
#include <avr/sleep.h>
#include <avr/wdt.h>

#include "hal.h"
#include "kernel.h"

#define TX_SIZE ((uint8_t)32) /* power of two */

static volatile uint32_t ms_count;
static volatile uint8_t  tx_buf[TX_SIZE];
static volatile uint8_t  tx_head;
static volatile uint8_t  tx_tail;

ISR(TIMER1_COMPA_vect)
{
    ms_count += (uint32_t)FW_TICK_MS;
    fw_tick_isr();
}

ISR(ADC_vect) { fw_adc_isr(); }

ISR(USART_UDRE_vect)
{
    if (tx_head == tx_tail) {
        UCSR0B &= (uint8_t)~_BV(UDRIE0);
    } else {
        UDR0 = tx_buf[tx_tail];
        tx_tail = (uint8_t)((tx_tail + 1U) & (TX_SIZE - 1U));
    }
}

void hal_init(void)
{
    cli();
    ms_count = 0U;
    tx_head = 0U;
    tx_tail = 0U;

    DDRB = _BV(PIN_ACT0) | _BV(PIN_ACT1) | _BV(PIN_ALARM);
    PORTB = 0U;
    DDRD &= (uint8_t)~_BV(PIN_DIN0);

    /* 16 MHz / 256 = 62.5 kHz */
    TCCR1A = 0U;
    TCCR1B = _BV(WGM12) | _BV(CS12);
    TCNT1 = 0U;
    OCR1A = (uint16_t)((62500UL * (uint32_t)FW_TICK_MS) / 1000UL - 1UL);
    TIMSK1 = _BV(OCIE1A);

    /* AVcc reference, clock / 128 = 125 kHz, interrupt on completion */
    ADMUX = _BV(REFS0);
    ADCSRA = _BV(ADEN) | _BV(ADIE) | _BV(ADPS2) | _BV(ADPS1) | _BV(ADPS0);

    /* 38400 baud, 8N1, transmit only */
    UBRR0 = 25U;
    UCSR0C = _BV(UCSZ01) | _BV(UCSZ00);
    UCSR0B = _BV(TXEN0);

    wdt_enable(WDTO_2S);
    set_sleep_mode(SLEEP_MODE_IDLE);
}

void adc_start(uint8_t channel)
{
    ADMUX = (uint8_t)(_BV(REFS0) | (channel & 0x07U));
    ADCSRA |= _BV(ADSC);
}

uint16_t adc_read(void) { return ADC; }

void gpio_write(uint8_t pin, bool level)
{
    const uint8_t irq = hal_irq_save();
    if (level) {
        PORTB |= (uint8_t)(1U << pin);
    } else {
        PORTB &= (uint8_t)~(1U << pin);
    }
    hal_irq_restore(irq);
}

bool gpio_read(uint8_t pin) { return (PIND & (uint8_t)(1U << pin)) != 0U; }

void uart_send(uint8_t byte)
{
    const uint8_t irq = hal_irq_save();
    const uint8_t next = (uint8_t)((tx_head + 1U) & (TX_SIZE - 1U));
    if (next != tx_tail) { /* full queue: drop, never block the control loop */
        tx_buf[tx_head] = byte;
        tx_head = next;
        UCSR0B |= _BV(UDRIE0);
    }
    hal_irq_restore(irq);
}

uint32_t millis(void)
{
    const uint8_t irq = hal_irq_save();
    const uint32_t now = ms_count;
    hal_irq_restore(irq);
    return now;
}

void watchdog_kick(void) { wdt_reset(); }

uint8_t hal_irq_save(void)
{
    const uint8_t state = SREG;
    cli();
    return state;
}

void hal_irq_restore(uint8_t state) { SREG = state; }

void hal_idle(void)
{
    fw_loop();
    /* Sleep until the next interrupt. The check and the sleep must be one
     * atomic step, or an interrupt in between would be slept through. */
    cli();
    if (!fw_work_pending()) {
        sleep_enable();
        sei(); /* takes effect after the next instruction */
        sleep_cpu();
        sleep_disable();
    }
    sei();
}

int main(void)
{
    hal_init();
    fw_init();
    sei();
#ifdef FW_OWN_MAIN_LOOP
    app_main();
#endif
    for (;;) { hal_idle(); }
}
