/*
 * guards.h - six safety checks, each switched on at build time.
 *
 *   -DQF_GUARD_RANGE=1     reading outside the electrically possible range
 *   -DQF_GUARD_RATE=1      reading changes faster than physics allows
 *   -DQF_GUARD_STUCK=1     raw ADC code frozen (a live sensor always has noise)
 *   -DQF_GUARD_RESPONSE=1  actuator is on but the reading does not respond
 *   -DQF_GUARD_MAX_ON=1    actuator on without a break for too long
 *   -DQF_GUARD_CROSS=1     the two sensors contradict each other
 *
 * Every guard that trips puts the device in its latched safe state with the
 * alarm on. Limits come from device.yaml through the build.
 */
#ifndef QF_GUARDS_H
#define QF_GUARDS_H

#include "kernel.h"

#ifndef QF_GUARD_RANGE
#define QF_GUARD_RANGE 0
#endif
#ifndef QF_GUARD_RATE
#define QF_GUARD_RATE 0
#endif
#ifndef QF_GUARD_STUCK
#define QF_GUARD_STUCK 0
#endif
#ifndef QF_GUARD_RESPONSE
#define QF_GUARD_RESPONSE 0
#endif
#ifndef QF_GUARD_MAX_ON
#define QF_GUARD_MAX_ON 0
#endif
#ifndef QF_GUARD_CROSS
#define QF_GUARD_CROSS 0
#endif

void guards_init(void);
void guards_check(const fw_input_t *in);

#endif
