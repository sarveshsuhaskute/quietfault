/* Tiny ATmega328P program: PB0 is on while ADC0 reads above half scale. */
#include <avr/io.h>

int main(void)
{
    DDRB = _BV(0);
    ADMUX = _BV(REFS0);
    ADCSRA = _BV(ADEN) | _BV(ADPS2) | _BV(ADPS1) | _BV(ADPS0);
    for (;;) {
        ADCSRA |= _BV(ADSC);
        while ((ADCSRA & _BV(ADSC)) != 0U) { }
        if (ADC > 511U) { PORTB |= _BV(0); } else { PORTB &= (uint8_t)~_BV(0); }
    }
}
