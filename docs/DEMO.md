# Demo script, 5 minutes

Before the demo: run `make demo` once, so everything is compiled. Then start `make dashboard` and open
http://127.0.0.1:8000. No internet connection is needed.

**0:00 The problem.** "This water tank pump works perfectly. But what if the level sensor lies? If the alarm goes on, someone
can help. The dangerous case is when nobody notices. QuietFault looks for the smallest fault of that kind."

**0:30 Search.** Page *Home*: choose *Water tank pump*, scenario *Normal day*, press *Start search*. While it runs: "Every run
simulates the pump firmware, the water and a broken sensor. The firmware cannot tell that it is being tested."
Read the result line aloud.

**1:15 Replay.** Press *Watch the replay*, then *Play*. "Blue is the true level, orange is what the firmware reads." Use
*Jump to: Wrong decision*, then *Tank overflows*. Scroll to *Why no check fired*: "These numbers are measured in this run."

**2:15 Try it.** Page *Try it yourself*: fault *Stuck at last value*, start 100 s, duration 72 s. It is silent. Shorten the
duration slowly until it becomes safe. "So there is a smallest duration."

**2:45 Fix.** Page *Fix*: "Left is before, right is after." Switch the recommended check off and on. Show the number of false
alarms. "Then the whole search is repeated, because a check may only move the problem to another fault."

**3:30 Real machine code.** Page *Report*, press *Run on simavr*. "The same C code, compiled for the ATmega328P, now runs as
AVR machine code in a simulator. Both sides should agree." Show the table, and flash and RAM.

**4:15 Honest limits.** In the terminal, show the last step of `make demo`: "A slow drift on a single sensor looks like a real
change. QuietFault then says that no tested software check catches it, and suggests a second sensor."

**4:40 Evaluation.** Open `evaluation/results/RESULTS.md`. "40 firmware variants, the same number of runs for every method, and
an answer key that the tool never sees. The last section shows published firmware that we did not write."

**If something fails:** `make demo` in the terminal shows the same story without the browser.
