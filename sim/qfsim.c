/* qfsim.c - see qfsim.h */
#include "qfsim.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

/* The sensors are ratiometric: 10 % of the supply at `lo`, 90 % at `hi`. */
#define V_LO   0.1
#define V_SPAN 0.8
#define ADC_FULL 1023.0
#define SPIKE_CHANCE 0.25

#define PIN_ACT0 0
#define PIN_ACT1 1
#define PIN_ALARM 2

struct qf_world {
    const qf_config *cfg;
    qf_result *res;
    float     *trace;
    int32_t    max_rows;
    int32_t    n_steps;   /* last step on which a hazard may start to count */
    int32_t    step;
    double     t;
    double     x[QF_STATES];
    double     p[QF_PARAMS];
    bool       out[8];
    double     truth[QF_SENSORS];     /* what a perfect sensor would show     */
    double     healthy[QF_SENSORS];   /* with noise, before faults, 0..1      */
    double     delivered[QF_SENSORS]; /* after faults, 0..1 of the supply     */
    uint16_t   code[QF_SENSORS];
    double    *history[QF_SENSORS];   /* healthy value of every past step     */
    double     hazard_since[QF_HAZARDS];
    uint8_t    rx_kind;               /* UART parser                          */
    int32_t    rx_value;
    int32_t    fw_state;
};

qf_world *qf_w = NULL;

/* ---- seeded noise: a pure function of (seed, stream, step) ---- */

static uint64_t mix(uint64_t z)
{
    z += 0x9E3779B97F4A7C15ULL;
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
    return z ^ (z >> 31);
}

static double uniform(uint64_t seed, uint32_t stream, int32_t step)
{
    const uint64_t h = mix(mix(seed ^ ((uint64_t)stream << 40)) + (uint64_t)(uint32_t)step);
    return ((double)(h >> 11) + 0.5) * (1.0 / 9007199254740992.0);
}

static double gauss(uint64_t seed, uint32_t stream, int32_t step)
{
    const double u = uniform(seed, stream, step);
    const double v = uniform(seed, stream + 1U, step);
    return sqrt(-2.0 * log(u)) * cos(6.283185307179586 * v);
}

static double clamp01(double v) { return v < 0.0 ? 0.0 : (v > 1.0 ? 1.0 : v); }

/* ---- fault injector ---- */

static double apply_fault(const qf_world *w, const qf_fault_cfg *f, int32_t index, double v)
{
    const qf_config *c = w->cfg;
    const int32_t s = f->sensor;
    const double since = w->t - f->start_s;

    switch (f->type) {
    case QF_STUCK_LAST: {
        int32_t k = (int32_t)ceil(f->start_s / c->dt_s - 1e-9) - 1;
        if (k < 0) { k = 0; }
        return w->history[s][k];
    }
    case QF_STUCK_VALUE:
        return V_LO + V_SPAN * f->param;
    case QF_OFFSET:
        return v + V_SPAN * f->param;
    case QF_DRIFT:
        return v + V_SPAN * f->param * (since / f->duration_s);
    case QF_SCALE:
        return V_LO + (v - V_LO) * (1.0 + f->param);
    case QF_DISCONNECTED:
        return f->param < 0.5 ? 0.0 : 1.0;
    case QF_SPIKES: {
        const uint32_t stream = 100U + 10U * (uint32_t)index;
        if (uniform(c->noise_seed, stream, w->step) < SPIKE_CHANCE) {
            const double sign = uniform(c->noise_seed, stream + 1U, w->step) < 0.5 ? -1.0 : 1.0;
            return v + sign * V_SPAN * f->param;
        }
        return v;
    }
    case QF_DELAY: {
        int32_t k = w->step - (int32_t)floor(f->param / c->dt_s + 0.5);
        if (k < 0) { k = 0; }
        return w->history[s][k];
    }
    case QF_STUCK_DIGITAL:
        return f->param < 0.5 ? 0.0 : 1.0;
    default:
        return v;
    }
}

static bool fault_active(const qf_world *w, const qf_fault_cfg *f)
{
    const double eps = 1e-6;
    return f->type != QF_NONE && f->duration_s > 0.0 && w->t >= f->start_s - eps &&
           w->t < f->start_s + f->duration_s - eps;
}

static void sample_sensors(qf_world *w)
{
    const qf_config *c = w->cfg;

    model_sense(w->x, w->p, w->truth);
    for (int32_t i = 0; i < c->n_sensors; i++) {
        const qf_sensor_cfg *s = &c->sensors[i];
        const bool analog = s->kind == QF_SENSOR_ADC;
        double v = w->truth[i];

        if (analog) {
            v += s->noise_sd * gauss(c->noise_seed, 10U * (uint32_t)i, w->step);
            v = clamp01(V_LO + V_SPAN * (v - s->lo) / (s->hi - s->lo));
        }
        w->healthy[i] = v;
        w->history[i][w->step] = v;

        for (int32_t k = 0; k < c->n_faults; k++) {
            const qf_fault_cfg *f = &c->faults[k];
            if (f->sensor == i && fault_active(w, f)) { v = apply_fault(w, f, k, v); }
        }
        v = clamp01(v);
        w->delivered[i] = v;
        w->code[i] = (uint16_t)floor(v * ADC_FULL + 0.5);

        double err = fabs(v - w->healthy[i]);
        if (analog) { err /= V_SPAN; }
        if (err > 1.0) { err = 1.0; }
        if (err > w->res->peak_error) { w->res->peak_error = err; }
    }
}

/* ---- hazards, on the TRUE state only ---- */

static void check_hazards(qf_world *w)
{
    const qf_config *c = w->cfg;

    for (int32_t i = 0; i < c->n_hazards && w->res->hazard < 0; i++) {
        const qf_hazard_cfg *h = &c->hazards[i];
        const double v = w->x[h->state];
        const bool bad = (h->above ? v > h->limit : v < h->limit) && (h->act < 0 || w->out[h->act]);

        if (!bad) {
            w->hazard_since[i] = -1.0;
        } else {
            if (w->hazard_since[i] < 0.0) { w->hazard_since[i] = w->t; }
            if (w->t - w->hazard_since[i] >= h->hold_s - 1e-6) {
                w->res->hazard = i;
                w->res->hazard_s = w->t;
            }
        }
    }
}

/* ---- recording ---- */

static void hash_output(qf_world *w, uint32_t what)
{
    /* A sum, so the order inside one step does not matter: on the AVR the UART
     * bytes leave the queue a little after the pins have changed. */
    w->res->output_hash += mix(((uint64_t)(uint32_t)w->step << 32) | what);
}

static void record(qf_world *w)
{
    if (w->trace == NULL || (w->step % w->cfg->trace_every) != 0 || w->res->trace_rows >= w->max_rows) {
        return;
    }
    float *r = w->trace + (size_t)w->res->trace_rows * QF_TRACE_COLS;
    r[0] = (float)w->t;
    for (int i = 0; i < QF_STATES; i++) { r[1 + i] = (float)w->x[i]; }
    for (int i = 0; i < QF_SENSORS; i++) {
        r[9 + i] = 0.0F;
        r[12 + i] = 0.0F;
        if (i < w->cfg->n_sensors) {
            const qf_sensor_cfg *s = &w->cfg->sensors[i];
            const bool analog = s->kind == QF_SENSOR_ADC;
            r[9 + i] = (float)w->truth[i];
            r[12 + i] = analog ? (float)(s->lo + (s->hi - s->lo) * (w->code[i] / ADC_FULL - V_LO) / V_SPAN)
                               : (float)w->code[i] / 1023.0F;
        }
    }
    r[15] = w->out[PIN_ACT0] ? 1.0F : 0.0F;
    r[16] = w->out[PIN_ACT1] ? 1.0F : 0.0F;
    r[17] = w->out[PIN_ALARM] ? 1.0F : 0.0F;
    r[18] = (float)w->fw_state;
    r[19] = (float)w->code[0];
    w->res->trace_rows++;
}

/* ---- life cycle ---- */

qf_world *world_open(const qf_config *cfg, qf_result *res, float *trace, int32_t max_rows)
{
    qf_world *w = calloc(1, sizeof *w);
    if (w == NULL) { return NULL; }
    memset(res, 0, sizeof *res);
    res->hazard = -1;
    res->hazard_s = -1.0;
    res->warn_s = -1.0;
    w->cfg = cfg;
    w->res = res;
    w->trace = trace;
    w->max_rows = max_rows;
    w->n_steps = (int32_t)floor(cfg->end_s / cfg->dt_s + 0.5);
    w->step = -1;
    memcpy(w->p, cfg->params, sizeof w->p);
    for (int i = 0; i < QF_HAZARDS; i++) { w->hazard_since[i] = -1.0; }
    const int32_t total = w->n_steps + (int32_t)ceil(cfg->grace_s / cfg->dt_s) + 4;
    for (int32_t i = 0; i < cfg->n_sensors; i++) {
        w->history[i] = malloc((size_t)total * sizeof(double));
        if (w->history[i] == NULL) {
            world_close(w);
            return NULL;
        }
    }
    model_init(w->x, w->p);
    qf_w = w;
    return w;
}

void world_close(qf_world *w)
{
    if (w == NULL) { return; }
    w->res->end_s = w->t;
    for (int i = 0; i < QF_SENSORS; i++) { free(w->history[i]); }
    free(w);
    qf_w = NULL;
}

bool world_step(qf_world *w)
{
    const qf_config *c = w->cfg;
    const qf_result *r = w->res;

    if (w->step >= 0) {
        /* Stop at the end of the scenario. If a hazard happened, keep going
         * until the grace period is over so a late warning still counts. */
        const bool verdict = r->hazard >= 0 && (r->warn_s >= 0.0 || w->t >= r->hazard_s + c->grace_s);
        const bool time_up = w->step >= w->n_steps;
        if (time_up && (r->hazard < 0 || verdict)) { return false; }
        if (verdict && !c->run_to_end) { return false; }
        model_step(w->x, w->p, w->out, c->dt_s);
    }
    w->step++;
    w->t = w->step * c->dt_s;
    for (int32_t i = 0; i < c->n_events; i++) {
        const qf_event_cfg *e = &c->events[i];
        if (w->t >= e->t - 1e-6 && w->t < e->t + c->dt_s - 1e-6) { w->p[e->param] = e->value; }
    }
    sample_sensors(w);
    if (w->step <= w->n_steps) { check_hazards(w); }
    record(w);
    return true;
}

/* ---- pins and UART ---- */

uint16_t world_adc(const qf_world *w, uint8_t channel)
{
    for (int32_t i = 0; i < w->cfg->n_sensors; i++) {
        const qf_sensor_cfg *s = &w->cfg->sensors[i];
        if (s->kind == QF_SENSOR_ADC && s->channel == channel) { return w->code[i]; }
    }
    return 0U;
}

bool world_input(const qf_world *w, uint8_t pin)
{
    for (int32_t i = 0; i < w->cfg->n_sensors; i++) {
        const qf_sensor_cfg *s = &w->cfg->sensors[i];
        if (s->kind == QF_SENSOR_DIGITAL && s->channel == pin) { return w->code[i] != 0U; }
    }
    return false;
}

static void warn(qf_world *w, int32_t kind)
{
    if (w->res->warn_s < 0.0 && ((w->cfg->warn_mask >> kind) & 1) != 0) {
        w->res->warn_s = w->t;
        w->res->warn_kind = kind;
    }
}

void world_output(qf_world *w, uint8_t pin, bool level)
{
    if (pin >= 8U || w->out[pin] == level) { return; }
    w->out[pin] = level;
    hash_output(w, 0x10000U | ((uint32_t)pin << 8) | (level ? 1U : 0U));
    if (pin == PIN_ACT0) { w->res->switches++; }
    if (pin == PIN_ALARM && level) { warn(w, QF_WARN_ALARM); }
}

void world_uart(qf_world *w, uint8_t byte)
{
    hash_output(w, byte);
    if (byte == 'S' || byte == 'E') {
        w->rx_kind = byte;
        w->rx_value = 0;
    } else if (byte >= '0' && byte <= '9') {
        w->rx_value = w->rx_value * 10 + (byte - '0');
    } else if (byte == '\n') {
        if (w->rx_kind == 'S') {
            w->fw_state = w->rx_value;
            if (w->rx_value == 9) { warn(w, QF_WARN_SAFE); }
        } else if (w->rx_kind == 'E') {
            if (w->rx_value < 64) { w->res->error_codes |= 1ULL << w->rx_value; }
            if (w->res->error_code == 0) { w->res->error_code = w->rx_value; }
            warn(w, QF_WARN_UART);
        }
        w->rx_kind = 0U;
    }
}

void world_watchdog_reset(qf_world *w) { w->res->watchdog_resets++; }

void qf_struct_sizes(int32_t *out4)
{
    out4[0] = (int32_t)sizeof(qf_config);
    out4[1] = (int32_t)sizeof(qf_result);
    out4[2] = QF_TRACE_COLS;
    out4[3] = (int32_t)sizeof(qf_fault_cfg);
}
