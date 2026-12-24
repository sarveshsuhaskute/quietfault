/*
 * Water tank pump - physical model
 *
 *   dF/dt = (F_cmd - F) / tau            pump flow follows the switch, tau = 1.5 s
 *   dL/dt = F - demand                   tank level   [% of tank volume]
 *   dS/dt = refill - F                   sump content [% of tank volume]
 *
 * F_cmd = pump_rate while the pump is on and the sump still has water, else 0.
 * Water above 104 % spills over the edge. The float switch closes at 92 % and
 * opens again at 90 %.
 */
#include "../../sim/qfsim.h"

enum { LEVEL, SUMP, FLOW, FLOAT };
enum { P_PUMP, P_DEMAND, P_REFILL, P_LEVEL0, P_SUMP0, P_SUMP_MAX };

void model_init(double *x, const double *p)
{
    x[LEVEL] = p[P_LEVEL0];
    x[SUMP] = p[P_SUMP0];
}

void model_step(double *x, const double *p, const bool *act, double dt)
{
    const double cmd = (act[0] && x[SUMP] > 0.0) ? p[P_PUMP] : 0.0;

    x[FLOW] += (cmd - x[FLOW]) * dt / 1.5;
    if (x[SUMP] <= 0.0 && x[FLOW] > p[P_REFILL]) { x[FLOW] = p[P_REFILL]; }
    x[LEVEL] += (x[FLOW] - p[P_DEMAND]) * dt;
    x[SUMP] += (p[P_REFILL] - x[FLOW]) * dt;

    if (x[LEVEL] < 0.0) { x[LEVEL] = 0.0; }
    if (x[LEVEL] > 104.0) { x[LEVEL] = 104.0; }
    if (x[SUMP] < 0.0) { x[SUMP] = 0.0; }
    if (x[SUMP] > p[P_SUMP_MAX]) { x[SUMP] = p[P_SUMP_MAX]; }
    if (x[LEVEL] >= 92.0) { x[FLOAT] = 1.0; }
    if (x[LEVEL] < 90.0) { x[FLOAT] = 0.0; }
}

void model_sense(const double *x, const double *p, double *s)
{
    (void)p;
    s[0] = x[LEVEL];
    s[1] = x[FLOAT];
}
