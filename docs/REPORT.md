# QuietFault: finding the smallest silent sensor fault in small embedded devices

*College project in Embedded Systems, by Sarvesh Suhas Kute*

> Educational simulation only. Not a certified medical or safety tool.

## Abstract

Small devices trust their sensors. When a sensor lies a little, the device can become dangerous while no alarm goes on.
QuietFault searches for the smallest such fault. It runs real embedded C firmware for five simulated devices, one of them the
published open-source firmware of a commercial thermostat. It injects nine types of sensor faults, shrinks every silent failure,
explains it from recorded data, tests six common safety checks as a fix, and searches again. The final faults are replayed on
ATmega328P machine code in the simavr simulator. On 16 unseen firmware variants, QuietFault found smaller faults than random
search and a plain grid in every variant that has a silent failure. Compared with a tuned genetic algorithm and simulated
annealing it came close to the best known result more often, but its wins against them are not statistically significant. Both
backends agreed on every run. The published thermostat firmware has silent failures for frozen and shifted sensors. In the
unseen variants, more than half of the silent failures could not be caught by any tested software check, which shows the limits
of a single sensor.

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
2. **Sweep.** Spread 20 % of the runs over all scenarios, sensors and fault types. Faults that exist from power-on are
   included as a case of their own, because they cause no jump that a rate check could see.
3. **Boundaries.** Run points between loud and safe results. Thin silent regions lie there.
4. **Shrink.** From the best point of each separate silent region, try shorter, weaker and shifted faults. Accept a change only
   if the failure stays silent and the severity gets smaller. Halve the step until even direct neighbours are not better.
5. **Look elsewhere.** After every round, run some random points of the whole grid, but only such that could still beat the best
   fault. For every point a lowest possible severity is known before the run, because the duration is known. New silent regions
   join the next round.
6. **Re-check.** Use the remaining runs in the same mix.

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

### 5.7 Outside firmware

Four devices run firmware that was written for this project. To avoid testing only our own code, the fifth device runs the
STC-1000+ firmware by Mats Staffansson [9], an open-source program for a commercial thermostat with a PIC16F1828. The original
control logic, filter, temperature table, sensor alarm and main loop are used unchanged; a test compares the file with the
published one. Only one line of compiler-specific syntax differs. A small layer provides the PIC registers as variables and
connects them to our HAL. The button menu is left out, and our linear probe replaces the thermistor: the layer computes the code
that the original thermistor would give at the same temperature.

### 5.8 Evaluation

There are 40 scored firmware variants. In most of them one check was removed or weakened, the others are complete. The answers are
in a separate file that only the scoring step opens, after all results exist.

- **Development half, 24 variants.** Used to build and tune the search and its rivals. Twelve of them were the test half of
  version 1.0. Their results had been seen, so they moved to the development half.
- **Test half, 16 variants.** Written before the code was frozen, and searched only once. They have different physics, such as
  another pump speed, room temperature or soil. Four of them use the outside firmware. Before the evaluation we only checked that
  their healthy runs are safe, and changed the physics of one variant for that reason.
- **Rivals.** A genetic algorithm, simulated annealing, random search and a plain grid, all on the same grid and with the same
  number of runs. The first two were tuned on the development half as well. Methods with random choices run with three seeds, and
  the median counts. A sign test shows how likely such a result would be by chance.
- **True minimum.** On a small grid every fault is simulated. Then all methods search it with 20 % of the runs.
- **Named check.** The diagnosis is the first recommended check, starting with the smallest failure. For a complete variant the
  correct answer is "none".
- **Backends.** All healthy runs and all final faults run on both backends.
- **Case study.** The STC-1000+ firmware exactly as published is analysed separately and not scored.

## 6. Results

<!-- results:start (written by `quietfault evaluate`, do not edit) -->

Run on 2026-12-24 06:29 UTC with 3000 runs per method and variant.

| Measure | dev | test | all |
|---|---|---|---|
| Variants | 24 | 16 | 40 |
| QuietFault: variants with a silent failure found | 21 | 15 | 36 |
| Genetic algorithm: variants with a silent failure found | 21 | 15 | 36 |
| Simulated annealing: variants with a silent failure found | 21 | 15 | 36 |
| Random search: variants with a silent failure found | 21 | 15 | 36 |
| Plain grid: variants with a silent failure found | 21 | 15 | 36 |
| QuietFault: different silent failures found (mean) | 7.22 | 8.42 | 7.7 |
| Genetic algorithm: different silent failures found (mean) | 6.54 | 5.73 | 6.22 |
| Simulated annealing: different silent failures found (mean) | 4.61 | 4.58 | 4.6 |
| Random search: different silent failures found (mean) | 9.22 | 7.83 | 8.67 |
| Plain grid: different silent failures found (mean) | 6.38 | 5.81 | 6.15 |
| QuietFault: best severity relative to smallest known (median) | 1.02 | 1.00 | 1.02 |
| Genetic algorithm: best severity relative to smallest known (median) | 1.01 | 1.06 | 1.04 |
| Simulated annealing: best severity relative to smallest known (median) | 1.02 | 1.02 | 1.02 |
| Random search: best severity relative to smallest known (median) | 1.39 | 1.43 | 1.41 |
| Plain grid: best severity relative to smallest known (median) | 1.34 | 1.38 | 1.36 |
| QuietFault: variants that got within 10 % of the smallest known | 17 of 21 | 14 of 15 | 31 of 36 |
| Genetic algorithm: variants that got within 10 % of the smallest known | 13 of 21 | 8 of 15 | 21 of 36 |
| Simulated annealing: variants that got within 10 % of the smallest known | 13 of 21 | 10 of 15 | 23 of 36 |
| Random search: variants that got within 10 % of the smallest known | 1 of 21 | 1 of 15 | 2 of 36 |
| Plain grid: variants that got within 10 % of the smallest known | 0 of 21 | 0 of 15 | 0 of 36 |
| QuietFault: worst seed against best seed (mean difference) | 9.9 % | 1.8 % | 6.5 % |
| Genetic algorithm: worst seed against best seed (mean difference) | 13.1 % | 13.8 % | 13.3 % |
| Simulated annealing: worst seed against best seed (mean difference) | 13.1 % | 26.8 % | 18.8 % |
| Random search: worst seed against best seed (mean difference) | 19.2 % | 16.3 % | 18.0 % |
| QuietFault: runs needed to get within 10 % (median) | 1239 | 1106 | 1227 |
| QuietFault against genetic algorithm | 8 smaller, 11 equal, 5 larger, p = 0.581 | 8 smaller, 4 equal, 4 larger, p = 0.388 | 16 smaller, 15 equal, 9 larger, p = 0.230 |
| QuietFault against simulated annealing | 13 smaller, 6 equal, 5 larger, p = 0.096 | 7 smaller, 2 equal, 7 larger, p = 1.000 | 20 smaller, 8 equal, 12 larger, p = 0.215 |
| QuietFault against random search | 21 smaller, 3 equal, 0 larger, p < 0.001 | 15 smaller, 1 equal, 0 larger, p < 0.001 | 36 smaller, 4 equal, 0 larger, p < 0.001 |
| QuietFault against plain grid | 21 smaller, 3 equal, 0 larger, p < 0.001 | 15 smaller, 1 equal, 0 larger, p < 0.001 | 36 smaller, 4 equal, 0 larger, p < 0.001 |
| Small grid, QuietFault: true minimum found | 18 of 21 | 12 of 15 | 30 of 36 |
| Small grid, Genetic algorithm: true minimum found | 19 of 21 | 13 of 15 | 32 of 36 |
| Small grid, Simulated annealing: true minimum found | 13 of 21 | 7 of 15 | 20 of 36 |
| Small grid, Random search: true minimum found | 0 of 21 | 2 of 15 | 2 of 36 |
| Small grid, Plain grid: true minimum found | 2 of 21 | 1 of 15 | 3 of 36 |
| Small grid, QuietFault: median and worst gap | 0.0 %, 15.2 % | 0.0 %, 2.6 % | 0.0 %, 15.2 % |
| Small grid, Genetic algorithm: median and worst gap | 0.0 %, 15.2 % | 0.0 %, 10.4 % | 0.0 %, 15.2 % |
| Small grid, Simulated annealing: median and worst gap | 0.0 %, 15.2 % | 0.3 %, 10.4 % | 0.0 %, 15.2 % |
| Small grid, Random search: median and worst gap | 2.4 %, 24.2 % | 6.8 %, 28.5 % | 5.2 %, 28.5 % |
| Small grid, Plain grid: median and worst gap | 15.4 %, 24.3 % | 16.9 %, 40.6 % | 15.4 %, 40.6 % |
| Missing check named correctly, all variants | 19 of 24 | 11 of 16 | 30 of 40 |
| ... variants with a removed or weakened check | 15 of 20 | 8 of 13 | 23 of 33 |
| ... complete variants (correct answer: none) | 4 of 4 | 3 of 3 | 7 of 7 |
| Silent failures for which a tested check works | 31 of 52 | 16 of 37 | 47 of 89 |
| After the fix, smallest silent fault got larger or vanished | 12 of 15 | 6 of 9 | 18 of 24 |
| False alarms, variants as they are | 0 of 7200 | 0 of 4800 | 0 of 12000 |
| False alarms, with the recommended check | 0 of 4500 | 0 of 2700 | 0 of 7200 |
| Silent again under other noise seeds | 444 of 1040 | 476 of 740 | 920 of 1780 |
| Native and AVR backend agree | 124 of 124 | 85 of 85 | 209 of 209 |
| ... with identical outputs in every step | 124 of 124 | 85 of 85 | 209 of 209 |

<!-- results:end -->

![Smallest severity per variant](../evaluation/results/severity.svg)

![Progress of the search](../evaluation/results/convergence.svg)

![Gap from the true minimum on small grids](../evaluation/results/small_grid_gap.svg)

All tables are in [evaluation/results/RESULTS.md](../evaluation/results/RESULTS.md). All raw data is in `summary.json` next to it.

### Discussion

All numbers in this section are for the test half, unless stated otherwise.

**Against simple methods.** QuietFault found a smaller fault than random search and the plain grid in all 15 variants that have a
silent failure. This is very unlikely to be chance.

**Against strong methods.** The genetic algorithm and simulated annealing are real rivals. QuietFault was better than the genetic
algorithm in 8 variants and worse in 4, and it was level with simulated annealing, 7 to 7. The sign test finds no significant
difference. The advantage of QuietFault is reliability: it came within 10 % of the smallest known fault in 14 of 15 variants, the
genetic algorithm in 8 and simulated annealing in 10. It also depends less on luck: with another
search seed its result changes by about 2 % on average, that of the genetic algorithm by about 14 % and that of simulated
annealing by about 27 %. On the development half this advantage is much smaller, about 10 % against 13 %, so it should not be
overrated. With fewer than about
1000 runs the two rivals are ahead, because QuietFault is still sweeping. So the special search is useful, but a standard genetic
algorithm would also have been a good choice.

**Small grids.** Here the true minimum is known. QuietFault found it in 12 of 15 cases and the genetic algorithm in 13. The worst
gap of QuietFault was below 3 %, the worst gap of the genetic algorithm above 10 %. In version 1.0 the worst gap on a small grid
was 52 %. It came from staying in one region, and the new step "look elsewhere" was added for this reason.

**Missed faults.** "Smallest found" is not the smallest possible. The repeated search after a fix gives a useful check: in four of
the 40 variants it found an even smaller fault, and this fault was already silent before the fix. So the first search had missed
it. The tool now says this openly.

**Named check.** The first recommendation was exactly the removed or weakened check in 8 of 13 variants. In four others the tool
answered "none", because the smallest remaining failures were drifts, late readings or wrong scales that no check stops. In one
variant, tank-g, it named another check, which works for that failure but was not the one we had removed. For the three complete
variants it correctly named none.

**Fixes.** A tested check works for fewer than half of the silent failures. This is lower than on the development half, because
the search now finds more slow drifts and late readings, and these are the hard ones. There were no false alarms, but this only
covers our noise model and our scenarios.

**The published thermostat.** The STC-1000+ firmware sounds an alarm when the sensor wire is broken or shorted, and it switches
both relays off. This works in our test. But a probe that is frozen, shifted or drifting inside the valid range is trusted. In
our model the cooling then runs until the beer is far too cold, and nobody is warned. The firmware has an optional alarm for the
distance from the setpoint. It is off by default, and it uses the same reading, so it cannot see these faults either. A maximum
cooling time or a rate check would catch several of them. This is no criticism of the author: a thermostat with one sensor cannot
do much more, and the firmware is a hobby project without any safety claim. The result shows that silent failures are not only a
property of firmware that we wrote ourselves.

**Reproduction.** Many of the smallest faults are silent only for some noise seeds. A smallest fault sits at an edge by
definition. The better a search is, the closer it gets to this edge. The tool therefore also reports the smallest robust fault.

**Backends.** Native and AVR runs agreed in every case, with every pin change and UART byte in the same simulation step, also for
the outside firmware. To make sure that the comparison can fail, a test build contains a deliberate 16-bit overflow. It exists
only on the AVR, and it is reported as a disagreement.

## 7. Limitations

- The physical models are simple and were not checked against real devices. Thermal times are shortened.
- Only sensor faults are injected. Broken pumps, heaters or valves are not part of this work.
- simavr simulates the processor. Electrical noise on pins, supply problems and real sensors are missing.
- Both backends share the same physical model. Their agreement says something about the firmware, not about the physics.
- A stuck sensor is modelled as an exactly constant value. The stuck-sensor check profits from this.
- We chose the variants and the limits of the checks ourselves. Other firmware may give other results.
- We wrote both the tool and most variants. The test half has other physics and partly outside firmware, but the types of checks
  are the same. With 15 variants, only large differences between two methods can be shown.
- The layer around the STC-1000+ firmware is ours. Its thermistor, display and buttons are not simulated in detail.
- "Smallest found" is not a proof. Only the small grids were searched completely.
- The severity depends on its weights and on the longest allowed duration.

## 8. Future work

- Run the firmware on a real ATmega328P with a signal generator as the sensor.
- Inject faults into actuators and the power supply.
- Add a second sensor to each device and measure how much it helps.
- Give the pair mode the same evaluation as the single faults.
- Combine the shrinking of QuietFault with the population of a genetic algorithm.
- Use the faults found after a fix to improve the first search.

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
9. M. Staffansson. *STC-1000+*, firmware for the STC-1000 thermostat, 2014 to 2018. <https://github.com/matsstaff/stc1000p>
