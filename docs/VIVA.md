# 28 likely questions

**1. What does QuietFault do?**
It breaks the simulated sensors of a small device in many ways and finds the smallest fault that causes danger without any
warning. Then it tests which safety check would have helped.

**2. What is a silent failure?**
The true physical state became dangerous, and the device gave no warning before that or within a short grace period after it.

**3. Why judge the hazard on the true state and not on the reading?**
Because the reading is what we break. If the sensor lies, only the true state tells whether something dangerous happened.

**4. Did you invent fault injection?**
No. It has been used for many years. Our focus is the smallest silent fault in small devices, together with tested fixes.

**5. Why is the smallest fault interesting?**
It shows how little has to go wrong. It is also easier to understand than a long and complicated failure.

**6. How do you compare different fault types?**
By severity: half of it is the largest reading error the fault caused, as a share of the sensor range. The other half is the
duration, as a share of the longest duration allowed. Both parts go from 0 to 1.

**7. Is a bigger fault always worse?**
No. A big jump triggers the range or rate check, so it is loud. A small one can stay below every limit. So the search never
assumes that bigger is worse.

**8. How does the search work?**
A spread-out sweep first, then points between silent and other results, then shrinking step by step while the failure stays
silent. At the end it checks the surroundings again.

**9. Is your result the smallest possible fault?**
We say "smallest found". Only when the complete grid was searched do we say "smallest on this grid".

**10. What are the two backends?**
The same C code is compiled for the Mac, which is very fast, and for the ATmega328P. The AVR machine code runs in simavr.

**11. Why do you need both?**
Searching needs thousands of runs. The AVR run then shows that the final faults also happen with the real machine code, with
16-bit integers and real interrupts.

**12. Is simavr the same as real hardware?**
No. It simulates the processor and its peripherals. It does not simulate electrical effects or real sensors.

**13. How does the firmware get its samples?**
A timer interrupt starts the ADC. The ADC interrupt adds the result to a sum. The main loop uses the average.

**14. Why `volatile`?**
Interrupts change these variables at any time. Without `volatile` the compiler could keep an old copy in a register.

**15. Why critical sections?**
The AVR reads 16 or 32 bits one byte at a time. An interrupt in between could mix old and new bytes. So we switch interrupts
off for a few instructions while copying.

**16. What does the watchdog do?**
It resets the chip if the main loop hangs. We kick it only when the timer interrupt still works, not blindly.

**17. What is the safe state?**
The actuators are off, the alarm is on, and an error code was sent. It is latched, so the device cannot switch itself back on.

**18. How does the stuck-sensor check work?**
A living sensor always has a little noise. If the ADC code is exactly the same for many seconds, the sensor is stuck.

**19. When would that check fail?**
When the sensor is stuck but electrical noise is still added after it. Then the actuator-response check is better: the pump is
on but the level does not rise.

**20. Why can software not find every fault?**
A slow drift on a single sensor looks exactly like a real change. The program has nothing to compare it with. Then only a
second sensor helps, and QuietFault says so.

**21. How do you know a fix does not cause false alarms?**
Every check is also run on many healthy runs with different noise, and we count the warnings.

**22. Why search again after adding a check?**
The check may only move the problem. For example, the rate check stops sudden offsets, and then a stuck sensor or a slow drift
becomes the smallest silent fault.

**23. How did you test the tool itself?**
We made 40 firmware variants, most with one check removed or weakened. The answers are in a file that only the scoring step
reads. 24 variants were used for development. The other 16 have different physics and were searched only once, at the end.

**24. How is a run reproducible?**
The noise is computed from a seed, the sensor number and the time step. The same seed always gives the same result, on any
number of cores.

**25. What did you compare your search with?**
Random search, a plain grid, a genetic algorithm and simulated annealing. All get the same grid and the same number of runs. We
also tuned the genetic algorithm and simulated annealing, so the comparison is fair. Our search clearly beats the simple ones.
Against the two strong ones it is more reliable, but the difference in wins is not statistically significant.

**26. Did you test firmware that you did not write?**
Yes. We run the open-source STC-1000+ firmware for a commercial thermostat. Its control logic is unchanged. It has an alarm for a
broken sensor wire, but by default none for a frozen or shifted sensor, so such faults are silent.

**27. How can firmware for a PIC run on your system?**
A small layer gives it the PIC registers as variables. Its endless main loop ends with a watchdog reset, and there we hand
control back to our timer.

**28. What would you do next?**
Test on real hardware, add faults in actuators, add a second sensor to each device, and measure the physical models against
real devices.
