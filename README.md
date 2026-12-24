# QuietFault

QuietFault finds the smallest sensor fault that makes a small embedded device dangerous **without any warning**. It explains
why it happened, adds a safety check to the firmware and searches again to see whether the check really helps.

Everything is software: the firmware is real C code for an ATmega328P, the sensors and the physics are simulated. It works
offline after setup.

> **Educational simulation only.** QuietFault is not a certified medical or safety tool. The baby incubator is a simple
> model, not a medical device.

![Replay of a silent failure](docs/img/replay.jpg)

## Setup (macOS on Apple Silicon)

You need the Xcode command line tools (`xcode-select --install`), Python 3.11 or newer, Node 20 or newer, and Homebrew.

```bash
make setup
```

This creates `.venv`, installs the Python packages and builds the dashboard. Then build the AVR tools:

```bash
brew install gmp mpfr libmpc isl
```

```bash
make avr
```

`make avr` builds avr-gcc and simavr from the official source code into `~/.quietfault/toolchain`. It checks every
download against a fixed checksum and needs no administrator rights. It takes a while (about 17 minutes on an M3 Pro),
but only once. Without it everything still works, except that results are marked "confirmation not done".

Check that all is well:

```bash
make test
```

## Use

```bash
make demo
```

The demo takes a few seconds when everything is compiled. The dashboard runs at http://127.0.0.1:8000 :

```bash
make dashboard
```

Command line (activate the environment first with `source .venv/bin/activate`):

| Command | What it does |
|---|---|
| `quietfault devices` | lists devices, scenarios and safety checks |
| `quietfault search tank` | searches, explains, tests the fixes and stores a result |
| `quietfault search tank --scenario normal --guards range,rate` | one scenario, other checks compiled in |
| `quietfault search tank --pairs --runs 2000` | optional: two faults at once, with a limit on the runs |
| `quietfault replay tank-1a2b3c` | shows a stored result on a timeline (`.2` at the end for the second finding) |
| `quietfault confirm tank-1a2b3c` | replays the final faults on AVR machine code in simavr |
| `quietfault evaluate` | runs the whole evaluation again, about 6 minutes (`make evaluate`) |
| `quietfault evaluate --redraw` | writes tables and charts again from the stored data |
| `quietfault demo` | the full story in the terminal |

| Start a search | Before and after a fix | Confirmation on AVR code |
|---|---|---|
| ![Home page](docs/img/home.jpg) | ![Fix page](docs/img/fix.jpg) | ![Report page](docs/img/confirm.jpg) |

## Words used here

- **Hazard:** a rule on the true physical state, for example "level above 100 % for 2 s".
- **Warning:** the alarm output is on, an error code was sent on the UART, or the firmware is in its safe state.
- **Silent failure:** a hazard, and no warning before it or within the grace period after it.
- **Loud failure:** a hazard, but with a warning. **Safe:** no hazard.
- **Magnitude:** the largest reading error the fault caused, as a share of the sensor range.
- **Severity:** (magnitude + duration / longest allowed duration) / 2. Smaller means a smaller fault.
- A fault counts only if the same scenario is safe without it. Otherwise it is reported as a firmware bug.

## Devices

| Device | Sensors | Hazards |
|---|---|---|
| Water tank pump | level, float switch | overflow, pump runs dry |
| Baby incubator (simulation) | temperature | too hot, too cold |
| Medicine fridge | temperature, door switch | medicine too warm or too cold for too long |
| Plant irrigation | soil moisture | flooding, drying out |
| STC-1000+ thermostat | temperature | beer too warm, beer too cold |

The first four devices run firmware written for this project. The fifth runs **real open-source firmware** for a commercial
thermostat, the [STC-1000+](https://github.com/matsstaff/stc1000p) by Mats Staffansson, with its control logic unchanged. See
[devices/stc1000/third_party](devices/stc1000/third_party/README.md).

Another device needs only a new folder `devices/<name>/` with `device.yaml`, `firmware.c` and `model.c`. Nothing else
changes. The dashboard draws a simple gauge for devices without their own picture.

## How it is built

```
firmware/    kernel, guards and HAL in C11, shared by all devices
devices/     per device: control code, physical model, settings
sim/         simulated world, fault injector, and the two backends
quietfault/  search, explanation, fixes, reports, web server, command line
web/         dashboard (React)
evaluation/  41 firmware variants, answer key, generated results
tests/       unit and end-to-end tests
```

The same firmware source runs on two backends. The **fast backend** compiles it for the Mac and uses virtual time. The
**confirm backend** compiles it with avr-gcc and runs the machine code in simavr. Both use the same physics, noise and faults,
so a difference can only come from the firmware on the chip.

## Results

In short, on 16 firmware variants that were never used for tuning:

- QuietFault always beat random search and a plain grid.
- Against a tuned genetic algorithm and simulated annealing it was more reliable, but not significantly better.
- Native and AVR runs agreed every time.
- Published open-source thermostat firmware also has silent failures.

See [evaluation/results/RESULTS.md](evaluation/results/RESULTS.md) for the generated numbers and
[docs/REPORT.md](docs/REPORT.md) for the discussion.

## Limitations

- The physical models are simple and were not compared with real devices. Times are shorter than in reality.
- Only sensor faults are injected, not broken pumps, heaters or valves.
- simavr simulates the processor, not electrical effects.
- A stuck sensor is modelled as an exactly constant value. With extra electrical noise the stuck-sensor check would miss it.
- The best severity depends on the chosen weights, on the grid and on the longest allowed duration.
- The search can miss a smaller fault. It says "smallest found", unless the whole grid was searched.

## Documents

[Report](docs/REPORT.md) · [Syllabus map](docs/SYLLABUS_MAP.md) · [Viva questions](docs/VIVA.md) · [Demo script](docs/DEMO.md)

## Licences of other software

simavr is licensed under the GPL version 3. It is not part of this repository; the setup script downloads it. The folder
`devices/stc1000` contains and builds on the STC-1000+ firmware and is therefore under the GPL version 3 or later.
