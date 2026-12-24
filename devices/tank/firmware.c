/*
 * Water tank pump controller.
 *
 * Keeps the tank between 40 % and 80 %. The float switch near the top is a
 * start interlock: the pump never starts while the float says "full".
 */
#include "../../firmware/kernel.h"

#define LEVEL_START  ((int32_t)4000) /* hundredths of a percent */
#define LEVEL_STOP   ((int32_t)8000)
#define LEVEL_HIGH   ((int32_t)9500)
#define LEVEL_LOW    ((int32_t)500)

void app_init(void) { fw_set_state(ST_IDLE); }

void app_control(const fw_input_t *in)
{
    const bool float_full = in->din;

    if (in->value > LEVEL_HIGH) {
        fw_warn(ERR_HIGH);
    } else if (in->value < LEVEL_LOW) {
        fw_warn(ERR_LOW);
    } else {
        /* reading is in the normal band */
    }

    switch (fw_state()) {
    case ST_IDLE:
        if ((in->value < LEVEL_START) && !float_full) {
            fw_set_state(ST_ACTIVE);
            fw_set_actuator(0U, true);
        }
        break;
    case ST_ACTIVE:
        if (in->value >= LEVEL_STOP) {
            fw_set_actuator(0U, false);
            fw_set_state(ST_IDLE);
        }
        break;
    default:
        fw_trip(ERR_OVERRUN); /* impossible state: fail safe */
        break;
    }
}

#ifndef QF_CROSS_FULL
#define QF_CROSS_FULL 8500
#endif
#ifndef QF_CROSS_NOT_FULL
#define QF_CROSS_NOT_FULL 9700
#endif

bool app_sensors_disagree(const fw_input_t *in)
{
    /* float says full while the level reads clearly lower, or the reverse */
    return (in->din && (in->value < (int32_t)QF_CROSS_FULL)) ||
           (!in->din && (in->value > (int32_t)QF_CROSS_NOT_FULL));
}

bool app_response_excused(const fw_input_t *in)
{
    (void)in;
    return false;
}
