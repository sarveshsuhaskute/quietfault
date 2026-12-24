/*
 * Plant irrigation - physical model
 *
 *   dW/dt = flow + rain - W / 150 s                 water on the surface
 *   dS/dt = W / 150 s - use * f(S) - drain(S)       moisture at the roots, %
 *
 * use is the water taken by plants and sun, f(S) = min(1, S / 15) stops it in
 * dry soil, drain(S) = (S - 70) / 5400 s above field capacity (70 %).
 * 100 % is saturated soil; more water runs off.
 */
#include "../../sim/qfsim.h"

enum { SOIL, SURFACE };
enum { P_FLOW, P_USE, P_RAIN, P_SOIL0 };

void model_init(double *x, const double *p) { x[SOIL] = p[P_SOIL0]; }

void model_step(double *x, const double *p, const bool *act, double dt)
{
    const double soak = x[SURFACE] / 150.0;
    const double dry = x[SOIL] < 15.0 ? x[SOIL] / 15.0 : 1.0;
    const double drain = x[SOIL] > 70.0 ? (x[SOIL] - 70.0) / 5400.0 : 0.0;

    x[SURFACE] += ((act[0] ? p[P_FLOW] : 0.0) + p[P_RAIN] - soak) * dt;
    x[SOIL] += (soak - p[P_USE] * dry - drain) * dt;
    if (x[SOIL] > 100.0) { x[SOIL] = 100.0; }
    if (x[SOIL] < 0.0) { x[SOIL] = 0.0; }
}

void model_sense(const double *x, const double *p, double *s)
{
    (void)p;
    s[0] = x[SOIL];
}
