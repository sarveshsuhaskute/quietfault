/*
 * Medicine fridge controller.
 *
 * Keeps the air between 3.8 and 5.2 deg C. Protects the compressor with a
 * minimum off time, stops it while the door is open, and has three alarms:
 * door left open, too warm, too cold. The warm alarm is paused while the door
 * is open, because warm air is then expected.
 */
#include "../../firmware/kernel.h"

#include <string.h>

#define COMPRESSOR 0U

#define TEMP_ON     ((int32_t)520) /* hundredths of a degree */
#define TEMP_OFF    ((int32_t)380)
#define ALARM_WARM  ((int32_t)800)
#define ALARM_COLD  ((int32_t)200)
#define ALARM_MS    ((uint32_t)600000) /* 10 min out of range */
#define DOOR_MS     ((uint32_t)180000) /* 3 min               */
#define MIN_OFF_MS  ((uint32_t)180000)

typedef struct {
    bool     was_running;
    uint32_t off_since_ms;
    uint32_t in_range_ms;
    uint32_t door_closed_ms;
    bool     door_was_open;
    int32_t  door_temp;
} app_state_t;

static app_state_t A;

void app_init(void)
{
    (void)memset(&A, 0, sizeof A);
    fw_set_state(ST_IDLE);
}

void app_control(const fw_input_t *in)
{
    const bool door_open = in->din;
    const bool warm = (in->value > ALARM_WARM) && !door_open;
    const bool cold = in->value < ALARM_COLD;

    if (!door_open) {
        A.door_closed_ms = in->now_ms;
    } else if ((in->now_ms - A.door_closed_ms) >= DOOR_MS) {
        fw_warn(ERR_DOOR);
    } else {
        /* door open for a short time: normal use */
    }

    if (!warm && !cold) {
        A.in_range_ms = in->now_ms;
    } else if ((in->now_ms - A.in_range_ms) >= ALARM_MS) {
        fw_warn(cold ? ERR_LOW : ERR_HIGH);
    } else {
        /* out of range, but not long enough yet */
    }

    switch (fw_state()) {
    case ST_IDLE:
        if ((in->value > TEMP_ON) && !door_open && ((in->now_ms - A.off_since_ms) >= MIN_OFF_MS)) {
            fw_set_state(ST_ACTIVE);
            fw_set_actuator(COMPRESSOR, true);
        }
        break;
    case ST_ACTIVE:
        if ((in->value < TEMP_OFF) || door_open) {
            fw_set_actuator(COMPRESSOR, false);
            fw_set_state(ST_IDLE);
            A.off_since_ms = in->now_ms;
        }
        break;
    default:
        fw_trip(ERR_OVERRUN);
        break;
    }
}

#ifndef QF_CROSS_DOOR_RISE
#define QF_CROSS_DOOR_RISE 40
#endif

bool app_sensors_disagree(const fw_input_t *in)
{
    /* an open door must warm the air; if it does not, one sensor is wrong */
    if (!in->din) {
        A.door_temp = in->value;
        return false;
    }
    return (in->value - A.door_temp) < (int32_t)QF_CROSS_DOOR_RISE;
}

bool app_response_excused(const fw_input_t *in) { return in->din; }
