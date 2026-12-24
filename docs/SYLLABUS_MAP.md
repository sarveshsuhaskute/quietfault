# Syllabus map

Where each embedded systems topic appears in this project.

| Topic | Where to look | What it shows |
|---|---|---|
| ADC | `firmware/hal_avr.c` (`adc_start`, `ADC_vect`), `firmware/kernel.c` (`fw_adc_isr`, `code_to_value`) | AVcc reference, prescaler 128 for a 125 kHz ADC clock, conversion-complete interrupt, averaging, integer scaling of the 10-bit code |
| Timers | `hal_init` in `firmware/hal_avr.c` | Timer1 in CTC mode, 16 MHz / 256, compare value computed from the tick length |
| Interrupts | `TIMER1_COMPA_vect`, `ADC_vect`, `USART_UDRE_vect` | short handlers that only move data and set flags |
| Volatile and critical sections | `isr_shared_t` and `fw_loop` in `firmware/kernel.c` | multi-byte data shared with interrupts is copied with interrupts off |
| GPIO | `gpio_write`, `gpio_read`, `debounce` | outputs on port B, input on port D, debounced switch |
| UART | `uart_send` in `firmware/hal_avr.c`, `send_error` in `firmware/kernel.c` | transmit ring buffer emptied by interrupt, 38400 baud, small text protocol (`S2`, `E12`) |
| Watchdog | `wdt_enable`, end of `fw_loop` | 2 s timeout, kicked only while the timer interrupt is alive |
| State machines | `devices/*/firmware.c` | idle, active and latched safe state, `default` branch fails safe |
| Sleep modes | `main` in `firmware/hal_avr.c` | idle sleep with an atomic check so that no interrupt is slept through |
| Real-time behaviour | `FW_CONTROL_MS`, `overrun` in `fw_adc_isr` | fixed control period; a missed deadline trips the safe state with `E30` |
| Hardware abstraction | `firmware/hal.h` with `hal_avr.c` and `sim/backend_native.c` | the same firmware source runs on two platforms |
| Data types | all firmware | only fixed-width types; the test build `QF_TEST_INT16_BUG` shows a 16-bit overflow that a PC would hide |
| Control | `devices/*/firmware.c` | two-point control with hysteresis, minimum off time for a compressor, soak time for watering |
| Sensors and noise | `sim/qfsim.c` (`sample_sensors`) | ratiometric sensor, noise, quantisation, broken wire detection |
| Safety checks | `firmware/guards.c` | range, rate, stuck, response, maximum on time and cross-check |
| Memory limits | `quietfault confirm` output | flash and RAM of the ATmega328P build |
| Simulation | `sim/backend_avr.c`, `devices/*/model.c` | AVR machine code in simavr wired to a physical model |
| Testing | `tests/`, `quietfault evaluate` | unit tests, fault injection, reproducible experiments, an answer key kept apart |
| Build configuration | `quietfault/build.py` | guards switched on at compile time with `-D` flags |
