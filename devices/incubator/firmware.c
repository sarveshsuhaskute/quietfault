/*
 * Baby incubator temperature controller (SIMULATION, not a medical device).
 *
 * Two-point control around 36.5 deg C. The fan brings in room air when the
 * reading is too warm. High and low temperature alarms work on the reading.
 */
#include "../../firmware/kernel.h"

#define HEATER 0U
#define FAN    1U

#define TEMP_ON    ((int32_t)3630) /* hundredths of a degree */
#define TEMP_OFF   ((int32_t)3670)
#define FAN_ON     ((int32_t)3730)
#define FAN_OFF    ((int32_t)3690)
#define ALARM_HIGH ((int32_t)3800)
#define ALARM_LOW  ((int32_t)3500)

void app_init(void) { fw_set_state(ST_IDLE); }

void app_control(const fw_input_t *in)
{
    if (in->value > ALARM_HIGH) {
        fw_warn(ERR_HIGH);
    } else if (in->value < ALARM_LOW) {
        fw_warn(ERR_LOW);
    } else {
        /* reading is in the normal band */
    }

    if (in->value > FAN_ON) {
        fw_set_actuator(FAN, true);
    } else if (in->value < FAN_OFF) {
        fw_set_actuator(FAN, false);
    } else {
        /* hysteresis: keep the fan as it is */
    }

    switch (fw_state()) {
    case ST_IDLE:
        if (in->value < TEMP_ON) {
            fw_set_state(ST_ACTIVE);
            fw_set_actuator(HEATER, true);
        }
        break;
    case ST_ACTIVE:
        if (in->value > TEMP_OFF) {
            fw_set_actuator(HEATER, false);
            fw_set_state(ST_IDLE);
        }
        break;
    default:
        fw_trip(ERR_OVERRUN);
        break;
    }
}

bool app_sensors_disagree(const fw_input_t *in)
{
    (void)in; /* only one sensor on this device */
    return false;
}

bool app_response_excused(const fw_input_t *in)
{
    (void)in;
    return false;
}
