/*
 * Fermentation chamber with an STC-1000+ thermostat - physical model
 *
 *   dq/dt = (cooling - q) / 60 s,   dh/dt = (heating - h) / 60 s
 *   dA/dt = (amb - A) / 3600 s - C * q + H * h + (B - A) / 1200 s
 *   dB/dt = (A - B) / 5400 s + ferment
 *
 * A is the air, B the beer, amb the room. Yeast produces a little heat.
 * The probe hangs in the air; the hazard is judged on the beer.
 */
#include "../../sim/qfsim.h"

enum { BEER, AIR, COLD, HEAT };
enum { P_AMBIENT, P_COOL, P_HEAT, P_FERMENT, P_TEMP0 };

void model_init(double *x, const double *p)
{
    x[AIR] = p[P_TEMP0];
    x[BEER] = p[P_TEMP0];
}

void model_step(double *x, const double *p, const bool *act, double dt)
{
    const double air = x[AIR];
    const double beer = x[BEER];

    x[AIR] += ((p[P_AMBIENT] - air) / 3600.0 - p[P_COOL] * x[COLD] + p[P_HEAT] * x[HEAT] + (beer - air) / 1200.0) * dt;
    x[BEER] += ((air - beer) / 5400.0 + p[P_FERMENT]) * dt;
    x[COLD] += ((act[0] ? 1.0 : 0.0) - x[COLD]) * dt / 60.0;
    x[HEAT] += ((act[1] ? 1.0 : 0.0) - x[HEAT]) * dt / 60.0;
}

void model_sense(const double *x, const double *p, double *s)
{
    (void)p;
    s[0] = x[AIR];
}
