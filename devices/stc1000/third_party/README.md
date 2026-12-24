# STC-1000+ firmware

Source: https://github.com/matsstaff/stc1000p (branch master, last change October 2018), copyright 2014 Mats Staffansson, GNU
General Public License version 3, see `LICENSE`. This is firmware for the STC-1000, a cheap commercial thermostat with a PIC16F1828.
Nobody working on QuietFault wrote it.

`stc1000p.h` and `eepromdata.c` are unchanged copies. `page0.c` has one change, made on 2026-12-24: in the interrupt declaration
`__interrupt 0` became `__interrupt(0)`, because other compilers cannot parse the original. The thermostat logic, the sensor error
alarm, the filter, the temperature table and the main loop are the original code. The button menu (`page1.c`) is not included.

`devices/stc1000/firmware.c` includes these files, so it is under the same licence.
