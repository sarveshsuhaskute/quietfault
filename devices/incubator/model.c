/*
 * Baby incubator (simulation) - physical model
 *
 *   dq/dt = (heater - q) / 20 s
 *   dA/dt = (G * q - loss * (1 + 0.6 * fan) * (A - room)) / 480 s
 *
 * A is the air temperature in deg C, q the heat really delivered (0..1), G the
 * temperature rise the heater can hold, loss 1.0 with the hood closed and
 * larger when a port is open. Thermal times are shorter than in a real
 * incubator so that a scenario fits into 40 minutes.
 */
#include "../../sim/qfsim.h"

enum { AIR, HEAT };
enum { P_ROOM, P_GAIN, P_LOSS, P_AIR0 };

void model_init(double *x, const double *p)
{
    x[AIR] = p[P_AIR0];
    x[HEAT] = 0.4;
}

void model_step(double *x, const double *p, const bool *act, double dt)
{
    const double heater = act[0] ? 1.0 : 0.0;
    const double loss = p[P_LOSS] * (act[1] ? 1.6 : 1.0);
    const double heat = x[HEAT];

    x[HEAT] += (heater - heat) * dt / 20.0;
    x[AIR] += (p[P_GAIN] * heat - loss * (x[AIR] - p[P_ROOM])) * dt / 480.0;
}

void model_sense(const double *x, const double *p, double *s)
{
    (void)p;
    s[0] = x[AIR];
}
