/* guards.c - see guards.h. All limits are integers in hundredths of a unit,
 * ADC codes or seconds, so nothing here needs floating point. */
#include "guards.h"

#include <string.h>

typedef struct {
    bool     primed;
    int32_t  prev_value;
    uint8_t  range_count;
    uint16_t stuck_code;
    uint32_t stuck_since_ms;
    bool     window_open;
    int32_t  window_value;
    uint32_t window_start_ms;
    bool     on_running;
    uint32_t on_since_ms;
    bool     cross_running;
    uint32_t cross_since_ms;
} guard_state_t;

static guard_state_t G;

void guards_init(void) { (void)memset(&G, 0, sizeof G); }

#if QF_GUARD_RANGE
/* QF_RANGE_LO_CODE, QF_RANGE_HI_CODE: ADC codes; QF_RANGE_STEPS: control steps */
static bool range_trips(const fw_input_t *in)
{
    const bool bad = (in->code < (uint16_t)QF_RANGE_LO_CODE) || (in->code > (uint16_t)QF_RANGE_HI_CODE);

    if (!bad) {
        G.range_count = 0U;
    } else if (G.range_count < 255U) {
        G.range_count++;
    }
    return G.range_count >= (uint8_t)QF_RANGE_STEPS;
}
#endif

#if QF_GUARD_RATE
/* QF_RATE_MAX_STEP: largest believable change per control step */
static bool rate_trips(const fw_input_t *in)
{
    int32_t delta = in->value - G.prev_value;

    if (delta < 0) { delta = -delta; }
    return G.primed && (delta > (int32_t)QF_RATE_MAX_STEP);
}
#endif

#if QF_GUARD_STUCK
/* QF_STUCK_S: seconds with exactly the same ADC code */
static bool stuck_trips(const fw_input_t *in)
{
    const bool same = G.primed && (in->code_min == in->code_max) && (in->code_min == G.stuck_code);

    if (!same) {
        G.stuck_code = in->code_max;
        G.stuck_since_ms = in->now_ms;
        return false;
    }
    return (in->now_ms - G.stuck_since_ms) >= ((uint32_t)QF_STUCK_S * 1000UL);
}
#endif

#if QF_GUARD_RESPONSE
/* QF_RESPONSE_S: length of one observation window in seconds
 * QF_RESPONSE_MIN: change expected in that window, signed: positive when the
 * actuator should raise the reading, negative when it should lower it */
static bool response_trips(const fw_input_t *in)
{
    if (!fw_actuator(0U) || app_response_excused(in)) {
        G.window_open = false;
        return false;
    }
    if (!G.window_open) {
        G.window_open = true;
        G.window_value = in->value;
        G.window_start_ms = in->now_ms;
        return false;
    }
    if ((in->now_ms - G.window_start_ms) < ((uint32_t)QF_RESPONSE_S * 1000UL)) {
        return false;
    }
    const int32_t change = in->value - G.window_value;
    const int32_t need = (int32_t)(QF_RESPONSE_MIN);

    G.window_value = in->value;
    G.window_start_ms = in->now_ms;
    return (need >= 0) ? (change < need) : (change > need);
}
#endif

#if QF_GUARD_MAX_ON
/* QF_MAX_ON_S: longest allowed time without a break */
static bool max_on_trips(const fw_input_t *in)
{
    if (!fw_actuator(0U)) {
        G.on_running = false;
        return false;
    }
    if (!G.on_running) {
        G.on_running = true;
        G.on_since_ms = in->now_ms;
    }
    return (in->now_ms - G.on_since_ms) >= ((uint32_t)QF_MAX_ON_S * 1000UL);
}
#endif

#if QF_GUARD_CROSS
/* QF_CROSS_S: seconds the contradiction must last */
static bool cross_trips(const fw_input_t *in)
{
    if (!app_sensors_disagree(in)) {
        G.cross_running = false;
        return false;
    }
    if (!G.cross_running) {
        G.cross_running = true;
        G.cross_since_ms = in->now_ms;
    }
    return (in->now_ms - G.cross_since_ms) >= ((uint32_t)QF_CROSS_S * 1000UL);
}
#endif

void guards_check(const fw_input_t *in)
{
#if QF_GUARD_RANGE
    if (range_trips(in)) { fw_trip(ERR_RANGE); }
#endif
#if QF_GUARD_RATE
    if (rate_trips(in)) { fw_trip(ERR_RATE); }
#endif
#if QF_GUARD_STUCK
    if (stuck_trips(in)) { fw_trip(ERR_STUCK); }
#endif
#if QF_GUARD_RESPONSE
    if (response_trips(in)) { fw_trip(ERR_RESPONSE); }
#endif
#if QF_GUARD_MAX_ON
    if (max_on_trips(in)) { fw_trip(ERR_MAX_ON); }
#endif
#if QF_GUARD_CROSS
    if (cross_trips(in)) { fw_trip(ERR_CROSS); }
#endif
    G.prev_value = in->value;
    G.primed = true;
}
