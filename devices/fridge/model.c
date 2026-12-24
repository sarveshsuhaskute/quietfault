/*
 * Medicine fridge - physical model
 *
 *   dq/dt = (compressor - q) / 60 s
 *   dA/dt = (amb - A) * k_leak - C * q + (M - A) / 900 s
 *   dM/dt = (A - M) / 2400 s
 *
 * A is the air temperature, M the temperature of the medicine, amb the room.
 * k_leak = 1/3600 s with the door closed and 1/450 s with the door open.
 * The sensor measures the air; the hazard is judged on the medicine.
 */
#include "../../sim/qfsim.h"

enum { MEDICINE, AIR, COLD };
enum { P_AMBIENT, P_COOL, P_DOOR, P_TEMP0 };

void model_init(double *x, const double *p)
{
    x[AIR] = p[P_TEMP0];
    x[MEDICINE] = p[P_TEMP0];
}

void model_step(double *x, const double *p, const bool *act, double dt)
{
    const double leak = p[P_DOOR] > 0.5 ? 1.0 / 450.0 : 1.0 / 3600.0;
    const double air = x[AIR];
    const double med = x[MEDICINE];
    const double cold = x[COLD];

    x[COLD] += ((act[0] ? 1.0 : 0.0) - cold) * dt / 60.0;
    x[AIR] += ((p[P_AMBIENT] - air) * leak - p[P_COOL] * cold + (med - air) / 900.0) * dt;
    x[MEDICINE] += (air - med) / 2400.0 * dt;
}

void model_sense(const double *x, const double *p, double *s)
{
    s[0] = x[AIR];
    s[1] = p[P_DOOR] > 0.5 ? 1.0 : 0.0;
}
