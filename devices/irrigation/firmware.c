/*
 * Plant irrigation controller.
 *
 * Opens the valve below 35 % soil moisture and closes it at 52 %. Water needs
 * time to reach the roots, so after watering the controller waits for the
 * soak time before it may water again.
 */
#include "../../firmware/kernel.h"

#include <string.h>

#define VALVE 0U

#define MOIST_ON   ((int32_t)3500) /* hundredths of a percent */
#define MOIST_OFF  ((int32_t)5200)
#define ALARM_WET  ((int32_t)8500)
#define ALARM_DRY  ((int32_t)2300)
#define SOAK_MS    ((uint32_t)600000)

typedef struct {
    bool     watered;
    uint32_t closed_ms;
} app_state_t;

static app_state_t A;

void app_init(void)
{
    (void)memset(&A, 0, sizeof A);
    fw_set_state(ST_IDLE);
}

void app_control(const fw_input_t *in)
{
    if (in->value > ALARM_WET) {
        fw_warn(ERR_HIGH);
    } else if (in->value < ALARM_DRY) {
        fw_warn(ERR_LOW);
    } else {
        /* reading is in the normal band */
    }

    switch (fw_state()) {
    case ST_IDLE:
        if ((in->value < MOIST_ON) && (!A.watered || ((in->now_ms - A.closed_ms) >= SOAK_MS))) {
            fw_set_state(ST_ACTIVE);
            fw_set_actuator(VALVE, true);
        }
        break;
    case ST_ACTIVE:
        if (in->value >= MOIST_OFF) {
            fw_set_actuator(VALVE, false);
            fw_set_state(ST_IDLE);
            A.watered = true;
            A.closed_ms = in->now_ms;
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
