# QuietFault: finding the smallest silent sensor fault in small embedded devices

*College project in Embedded Systems, by Sarvesh Suhas Kute*

> Educational simulation only. Not a certified medical or safety tool.

## Abstract

Small devices trust their sensors. When a sensor lies a little, the device can become dangerous while no alarm goes on.
QuietFault searches for the smallest such fault. It runs real embedded C firmware for four simulated devices, injects nine types
of sensor faults, and shrinks every silent failure it finds. It explains each failure from recorded data, tests six common
safety checks as a fix, and searches again with the fix in place. The final faults are replayed on ATmega328P machine code in
the simavr simulator. On 24 firmware variants and with the same number of runs, QuietFault never found a larger smallest fault
than random search or a plain grid. Both backends agreed on every run. The tool named the removed safety check in 13 of 20
variants and answered "none" in the other seven. About half of the silent failures could not be caught by any tested software
check. This shows that a single sensor has limits that software alone cannot remove.

## 1. Problem

A small controller believes its sensors. If a sensor lies, the controller can do something dangerous while everything looks
normal. If an alarm goes on, a person can still act. The worst case is a dangerous state **without** a warning: a silent
failure.

Testing usually checks large and obvious faults, such as a broken wire. But a large fault is often easy to notice, because it
triggers a check. A small fault can pass below every limit. So the question of this project is: *what is the smallest sensor
fault that makes the device dangerous without any warning, and which simple check would stop it?*

## 2. Objectives

1. Run real embedded C firmware against a simulated physical process with a broken sensor.
2. Find the smallest silent fault with as few simulation runs as possible.
3. Explain each failure from recorded data.
4. Test six common safety checks, recommend the simplest one that works, and search again.
5. Confirm the final faults on real AVR machine code.
6. Measure all of this against simple baselines and against an answer key.

## 3. Related work

Fault injection is an old and well-established method. This project does not invent it.

- **Faults in dependable embedded systems.** Solouki, Angizi and Violante [1] survey fault tolerance methods and software-based
  mitigation for embedded systems, and discuss fault injection as a way to assess them.
- **Real sensor faults.** Sharma, Golubchik and Govindan [2] looked at real sensor network data. They describe short spikes,
  long noisy periods and constant readings, and compare four groups of detection methods. They found that simple rules can be
  very accurate, but depend strongly on well-chosen limits. Our guards are such rules.
- **Smart search for dangerous faults.** Jha et al. [3] use machine learning to choose faults for autonomous vehicles. They
  report 561 safety-critical faults in less than 4 hours, while several weeks of random injection found none. Moradi [4]
  also uses simulation-based fault injection to find catastrophic faults in cyber-physical systems more efficiently.
- **Falsification.** Ramezani et al. [5] search for inputs that break a specification of a simulated system and try to need
  few simulations. Tuncali et al. [6] generate tests for autonomous vehicles from written requirements, with sensor models.
- **Making failures small.** Hildebrandt and Zeller [7] shrink a failing program input step by step to a minimal one that still
  fails. We use the same idea for the size and duration of a sensor fault.

**What is different here.** Most of this work looks for faults that cause a failure at all, or for the most severe ones. We
look for the *smallest* fault whose failure is also *silent*, in very small devices, and we test a fix for each one. We make
no claim that the single parts are new.

## 4. Architecture

```mermaid
flowchart LR
  subgraph World["Simulated world in C, shared by both backends"]
    P[Physical model] --> S[Sensor and noise] --> F[Fault injector]
    P --> H[Hazard rules on the true state]
  end
  F -- ADC code, switch --> FW[Firmware in C with HAL]
  FW -- pins --> P
  FW -- alarm, UART --> W[Warning rules]
  H --> V{Safe, loud or silent}
  W --> V
  V --> Q[Search and shrink] --> F
  Q --> E[Explanation from traces] --> G[Guard tests] --> Q
  G --> R[Report and dashboard]
```

The firmware runs on two backends:

| | Fast backend | Confirm backend |
|---|---|---|
| Compiler | clang, for the Mac | avr-gcc, for the ATmega328P |
| Time | virtual, tick by tick | processor cycles in simavr [8] |
| Interrupts | called in the order the hardware would raise them | real timer, ADC and UART interrupts |
| Used for | searching | replaying the final faults |

The fault injector sits between the sensor model and the ADC or the input pin. The firmware cannot tell that it is being tested.

## 5. Method

### 5.1 Firmware

All devices share a small kernel. A timer interrupt starts the ADC. The ADC interrupt collects samples. The main loop runs one
control step with the average, first the guards and then the state machine of the device. Data shared with interrupts is copied
in a critical section. The watchdog is kicked only while the timer interrupt is alive. All firmware uses integers of fixed width
and no floating point.

### 5.2 Definitions

| Word | Meaning |
|---|---|
| Hazard | a rule on the true state, for example level above 100 % for 2 s |
| Warning | alarm output on, error code on the UART, or safe state entered |
| Silent failure | hazard, and no warning before it or within the grace period after it |
| Loud failure | hazard, but with a warning in time |
| Safe | no hazard |

A fault counts only if the same scenario with the same noise is safe without the fault. If not, it is a firmware bug.

### 5.3 Severity

Nine fault types must be compared with one number. We measure the effect, not the setting:

- magnitude *m*: the largest difference between the reading with and without the fault, as a share of the sensor range. It is
  measured until the outcome is decided, so what a long drift would do after that does not count
- duration *d*: the fault duration, as a share of the longest duration allowed for the device
- severity = (*m* + *d*) / 2

The equal weights are a choice, not a law of nature. Therefore the tool also reports the trade-off curve: all silent faults for
which no other one is both weaker and shorter.

### 5.4 Search

1. **Baseline.** Run every scenario without a fault.
2. **Sweep.** Spread 30 % of the runs over all scenarios, sensors and fault types. Faults that exist from power-on are
   included as a case of their own, because they cause no jump that a rate check could see.
3. **Boundaries.** Run points between loud and safe results. Thin silent regions lie there.
4. **Shrink.** From the best point of each separate silent region, try shorter, weaker and shifted faults. Accept a change only
   if the failure stays silent and the severity gets smaller. Halve the step until even direct neighbours are not better.
5. **Re-check.** Use the remaining runs around the best points and at distant start times.

The search never assumes that a bigger fault is worse. Every reported point was really simulated. The final faults run again
with 20 noise seeds. The smallest fault often sits right at an edge, so the tool also names the smallest one that is silent with
at least 90 % of the seeds.

### 5.5 Explanation

The same scenario is recorded with and without the fault. The *wrong decision* is the start of the longest period before the
hazard in which the actuator pushes towards the danger, while it does not in the healthy run. For every check the tool compares
the measured value with the limit, for example "pump on for at most 82 s, limit 200 s".

### 5.6 Safety checks

| Check | Idea |
|---|---|
| Range | the reading is electrically impossible |
| Maximum on time | the actuator runs without a break for too long |
| Rate of change | the reading jumps faster than physics allows |
| Stuck sensor | the ADC code does not change at all, although a real sensor has noise |
| Actuator response | the actuator is on, but the reading does not follow |
| Cross-check | two sensors contradict each other |

Each check is tested alone and in pairs: on the smallest fault, on its robust version, on versions that last 1.5 and 2 times
longer, and with five noise seeds. It works only if no tested run stays silent. The longer versions matter, because some checks
only notice the moment when the sensor recovers. The simplest check that works, with at most 1 % false alarms, is recommended.
Then the whole search runs again with the check switched on. If nothing works, the tool says so.

### 5.7 Evaluation

There are 24 firmware variants, six per device. In 20 of them one check was removed or weakened. Four are complete. The answers
are in a separate file that only the scoring step opens, after all results exist. Twelve variants were used during development.
The other twelve were run only for the final evaluation.

- **Baselines.** Random search and a plain grid, on the same grid and with the same number of runs.
- **True minimum.** On a small grid every fault is simulated. Then all methods search it with 20 % of the runs.
- **Named check.** The diagnosis is the first recommended check, starting with the smallest failure. For a complete variant the
  correct answer is "none".
- **Backends.** All healthy runs and all final faults run on both backends.

## 6. Results

<!-- results:start (written by `quietfault evaluate`, do not edit) -->

Run on 2026-12-24 05:30 UTC with 3000 runs per method and variant.

| Measure | dev | test | all |
|---|---|---|---|
| Variants | 12 | 12 | 24 |
| QuietFault: variants with a silent failure found | 10 | 11 | 21 |
| Random search: variants with a silent failure found | 10 | 11 | 21 |
| Plain grid: variants with a silent failure found | 10 | 11 | 21 |
| QuietFault: different silent failures found (mean) | 9.42 | 10.67 | 10.04 |
| Random search: different silent failures found (mean) | 9.08 | 9.43 | 9.26 |
| Plain grid: different silent failures found (mean) | 6.33 | 6.42 | 6.38 |
| QuietFault: best severity relative to smallest known (median) | 1.00 | 1.00 | 1.00 |
| Random search: best severity relative to smallest known (median) | 1.46 | 1.43 | 1.43 |
| Plain grid: best severity relative to smallest known (median) | 1.31 | 1.30 | 1.30 |
| QuietFault: variants that got within 10 % of the smallest known | 10 of 10 | 11 of 11 | 21 of 21 |
| Random search: variants that got within 10 % of the smallest known | 0 of 10 | 1 of 11 | 1 of 21 |
| Plain grid: variants that got within 10 % of the smallest known | 0 of 10 | 0 of 11 | 0 of 21 |
| QuietFault: runs needed to get within 10 % (median) | 1654 | 1637 | 1640 |
| QuietFault against random search | 10 smaller, 2 equal, 0 larger | 11 smaller, 1 equal, 0 larger | 21 smaller, 3 equal, 0 larger |
| QuietFault against plain grid | 10 smaller, 2 equal, 0 larger | 11 smaller, 1 equal, 0 larger | 21 smaller, 3 equal, 0 larger |
| Small grid, QuietFault: true minimum found | 8 of 10 | 10 of 11 | 18 of 21 |
| Small grid, Random search: true minimum found | 0 of 10 | 0 of 11 | 0 of 21 |
| Small grid, Plain grid: true minimum found | 2 of 10 | 1 of 11 | 3 of 21 |
| Small grid, QuietFault: median and worst gap | 0.0 %, 52.5 % | 0.0 %, 2.6 % | 0.0 %, 52.5 % |
| Small grid, Random search: median and worst gap | 4.7 %, 24.3 % | 4.0 %, 24.3 % | 4.0 %, 24.3 % |
| Small grid, Plain grid: median and worst gap | 11.4 %, 24.3 % | 15.4 %, 24.3 % | 15.4 %, 24.3 % |
| Missing check named correctly, all variants | 8 of 12 | 9 of 12 | 17 of 24 |
| ... variants with a removed or weakened check | 6 of 10 | 7 of 10 | 13 of 20 |
| ... complete variants (correct answer: none) | 2 of 2 | 2 of 2 | 4 of 4 |
| Silent failures for which a tested check works | 14 of 30 | 17 of 33 | 31 of 63 |
| After the fix, smallest silent fault got larger or vanished | 5 of 6 | 6 of 7 | 11 of 13 |
| False alarms, variants as they are | 0 of 3600 | 0 of 3600 | 0 of 7200 |
| False alarms, with the recommended check | 0 of 1800 | 0 of 2100 | 0 of 3900 |
| Silent again under other noise seeds | 390 of 600 | 470 of 660 | 860 of 1260 |
| Native and AVR backend agree | 66 of 66 | 69 of 69 | 135 of 135 |
| ... with identical outputs in every step | 66 of 66 | 69 of 69 | 135 of 135 |

<!-- results:end -->

![Smallest severity per variant](../evaluation/results/severity.svg)

![Progress of the search](../evaluation/results/convergence.svg)

![Gap from the true minimum on small grids](../evaluation/results/small_grid_gap.svg)

All tables are in [evaluation/results/RESULTS.md](../evaluation/results/RESULTS.md). All raw data is in `summary.json` next to it.

### Discussion

**Search.** With the same number of runs, QuietFault found the smallest silent fault of the three methods in all 21 variants that
have one, in the development half and in the test half. Random search and the plain grid found *a* silent failure in the same
variants, so finding any silent failure is not hard here. Finding a small one is. The measure "relative to the smallest known"
uses the best result of the three methods, not the true minimum, because the fine grid has millions of points. The advantage
needs enough runs: the progress chart shows that below about 900 runs random search is ahead, because QuietFault is still
sweeping. With a very small budget random search is the better choice.

**Small grids.** Here the true minimum is known. QuietFault found it in 18 of 21 cases with a fifth of the runs. In three fridge
variants it did not. In the worst one its result was more than 50 % above the minimum, while the plain grid hit the minimum
exactly. The fridge has narrow silent regions, because the rate check or the range of the alarms makes most large faults loud.
A search that follows good points can stay in the wrong region. The two large misses are development variants, so this weakness
was already visible there. We did not tune the search after the final evaluation, because that would spoil the test half.

**Named check.** In 13 of 20 variants the first recommendation was exactly the check that had been removed or weakened. In the
other seven the tool never named a wrong check. It answered "none", for two reasons. In two tank variants the remaining checks
already covered the missing one, so there was no silent failure to diagnose. In the other five the smallest silent failures were
slow drifts, late readings or wrong scales from power-on, and no single check or pair stopped them reliably. Our answer key
counts all of these as wrong.

**Fixes.** For about half of the silent failures a tested check works, most often the stuck-sensor check. After the fix the
smallest silent fault was larger or gone in 11 of 13 variants. In two incubator variants it stayed the same: no check catches
the smallest failure there (late readings), so the recommended check closes only a larger one. This is why the search must be
repeated after a fix. There were no false alarms, but this only covers our noise model and our scenarios.

**What software cannot see.** The faults that remain are mostly slow drifts and wrong scales that exist from power-on. The
readings look like a normal process. Only an independent second sensor can help. In the tank this can be seen directly: with
the float switch as second sensor and the cross-check, no silent failure was left in variant tank-d.

**Reproduction.** About two thirds of the repeated runs with other noise seeds were silent again. The smallest fault sits at an
edge by definition, so small changes push it over. The tool therefore also reports the smallest robust fault.

**Backends.** Native and AVR runs agreed in every case, with every pin change and UART byte in the same simulation step. To make
sure that the comparison can fail, a test build contains a deliberate 16-bit overflow. It exists only on the AVR, and it is
reported as a disagreement.

## 7. Limitations

- The physical models are simple and were not checked against real devices. Thermal times are shortened.
- Only sensor faults are injected. Broken pumps, heaters or valves are not part of this work.
- simavr simulates the processor. Electrical noise on pins, supply problems and real sensors are missing.
- Both backends share the same physical model. Their agreement says something about the firmware, not about the physics.
- A stuck sensor is modelled as an exactly constant value. The stuck-sensor check profits from this.
- We chose the variants and the limits of the checks ourselves. Other firmware may give other results.
- The test half is less independent than planned. A weakened check that never fires behaves like a removed one, so some test
  variants have the same smallest silent fault as a development variant (see the equal numbers in the results table).
- "Smallest found" is not a proof. Only the small grids were searched completely.
- The severity depends on its weights and on the longest allowed duration.

## 8. Future work

- Run the firmware on a real ATmega328P with a signal generator as the sensor.
- Inject faults into actuators and the power supply.
- Add a second sensor to each device and measure how much it helps.
- Give the pair mode the same evaluation as the single faults.

## References

All sources were opened and read for this report, at least the abstract and the parts cited.

1. M. Amel Solouki, S. Angizi, M. Violante. *Dependability in Embedded Systems: A Survey of Fault Tolerance Methods and
   Software-Based Mitigation Techniques*, 2024. <https://arxiv.org/pdf/2404.10509>
2. A. B. Sharma, L. Golubchik, R. Govindan. *Sensor Faults: Detection Methods and Prevalence in Real-World Datasets*, 2010.
   <https://qed.usc.edu/papers/SharmaGG10.pdf>
3. S. Jha et al. *ML-based Fault Injection for Autonomous Vehicles: A Case for Bayesian Fault Injection*, 2019.
   <https://arxiv.org/abs/1907.01051>
4. M. Moradi. *Optimizing simulated-assisted verification of safety properties of cyber-physical systems*, thesis, University of
   Antwerp, 2024 (abstract). <https://repository.uantwerpen.be/link/irua/202308>
5. Z. Ramezani, K. Šehić, L. Nardi, K. Åkesson. *Falsification of Cyber-Physical Systems using Bayesian Optimization*, 2025
   version. <https://arxiv.org/abs/2209.06735>
6. C. E. Tuncali et al. *Requirements-driven Test Generation for Autonomous Vehicles with Machine Learning Components*, 2019.
   <https://arxiv.org/abs/1908.01094>
7. R. Hildebrandt, A. Zeller. *Simplifying Failure-Inducing Input*, 2000.
   <https://www.cs.columbia.edu/~junfeng/08fa-e6998/sched/readings/delta-debug-2.pdf>
8. simavr, an AVR simulator. <https://github.com/buserror/simavr>
