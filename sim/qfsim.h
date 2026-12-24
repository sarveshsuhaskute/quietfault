/*
 * qfsim.h - the simulated world: physics, sensors, fault injection, hazard
 * rules and recording. Both backends link this same code, so the only thing
 * that differs between them is what executes the firmware.
 *
 * The structs below are mirrored in quietfault/csim.py (checked at load time
 * through qf_struct_sizes).
 */
#ifndef QFSIM_H
#define QFSIM_H

#include <stdbool.h>
#include <stdint.h>

#define QF_STATES  8
#define QF_PARAMS  16
#define QF_SENSORS 3
#define QF_HAZARDS 4
#define QF_EVENTS  24
#define QF_FAULTS  2
#define QF_ACTS    2
#define QF_TRACE_COLS 20

enum { QF_SENSOR_ADC = 0, QF_SENSOR_DIGITAL = 1 };

/* fault types; the numbers are shared with quietfault/faults.py */
enum {
    QF_NONE = 0,
    QF_STUCK_LAST = 1,    /* param unused                                      */
    QF_STUCK_VALUE = 2,   /* param = reading, 0..1 of the sensor span          */
    QF_OFFSET = 3,        /* param = error added, fraction of span             */
    QF_DRIFT = 4,         /* param = error reached at the end, fraction of span*/
    QF_SCALE = 5,         /* param = gain error, reading * (1 + param)         */
    QF_DISCONNECTED = 6,  /* param < 0.5 reads minimum, else maximum           */
    QF_SPIKES = 7,        /* param = spike height, fraction of span            */
    QF_DELAY = 8,         /* param = delay in seconds                          */
    QF_STUCK_DIGITAL = 9, /* param < 0.5 stuck open (0), else stuck closed (1) */
};

typedef struct {
    int32_t kind;
    int32_t channel;  /* ADC channel or input pin             */
    double  lo, hi;   /* engineering range of an analog sensor */
    double  noise_sd; /* engineering units                     */
} qf_sensor_cfg;

typedef struct {
    int32_t state;     /* index of the true state that is watched  */
    int32_t above;     /* 1: dangerous above limit, 0: below limit */
    double  limit;
    double  hold_s;    /* must last this long                      */
    int32_t act;       /* -1, or: only while this actuator is on   */
    int32_t pad;
} qf_hazard_cfg;

typedef struct {
    double  t;
    int32_t param;
    int32_t pad;
    double  value;
} qf_event_cfg;

typedef struct {
    int32_t type;
    int32_t sensor;
    double  start_s;
    double  duration_s;
    double  param;
} qf_fault_cfg;

typedef struct {
    double   dt_s;
    double   end_s;
    double   grace_s;
    uint64_t noise_seed;
    int32_t  n_sensors, n_hazards, n_events, n_faults;
    int32_t  run_to_end; /* 1: do not stop early (used for traces)       */
    int32_t  trace_every; /* record every n-th step                      */
    int32_t  warn_mask;  /* bit n set: warning channel n (QF_WARN_*) counts */
    int32_t  pad;
    double   params[QF_PARAMS];
    qf_sensor_cfg sensors[QF_SENSORS];
    qf_hazard_cfg hazards[QF_HAZARDS];
    qf_event_cfg  events[QF_EVENTS];
    qf_fault_cfg  faults[QF_FAULTS];
} qf_config;

enum { QF_WARN_NONE = 0, QF_WARN_ALARM = 1, QF_WARN_UART = 2, QF_WARN_SAFE = 3 };

typedef struct {
    int32_t  hazard;          /* index of the first hazard, -1 if none         */
    int32_t  warn_kind;       /* which channel warned first                    */
    double   hazard_s;        /* -1 if none                                    */
    double   warn_s;          /* first warning, -1 if none                     */
    double   peak_error;      /* largest reading error caused by the faults,
                                 as a fraction of the sensor span (0..1)       */
    double   end_s;           /* when the run stopped                          */
    int32_t  error_code;      /* first E<nn> code on the UART, 0 if none       */
    int32_t  watchdog_resets;
    int32_t  switches;        /* actuator 0 changes                            */
    int32_t  trace_rows;
    uint64_t error_codes;     /* bit n set: E<n> was sent at least once        */
    uint64_t output_hash;     /* every pin change and UART byte with its step  */
} qf_result;

/* ---- device model, one per device (devices/<name>/model.c) ---- */
void model_init(double *x, const double *p);
void model_step(double *x, const double *p, const bool *act, double dt);
/* true sensor inputs: analog in engineering units, digital as 0 or 1 */
void model_sense(const double *x, const double *p, double *s);

/* ---- world, used by the backends ---- */
typedef struct qf_world qf_world;
extern qf_world *qf_w; /* the running world; one run at a time per process */

qf_world *world_open(const qf_config *cfg, qf_result *res, float *trace, int32_t max_rows);
void      world_close(qf_world *w);
bool      world_step(qf_world *w); /* advance to the next step; false = finished */
uint16_t  world_adc(const qf_world *w, uint8_t channel);
bool      world_input(const qf_world *w, uint8_t pin);
void      world_output(qf_world *w, uint8_t pin, bool level);
void      world_uart(qf_world *w, uint8_t byte);
void      world_watchdog_reset(qf_world *w);

/* ---- the one entry point of each backend library ---- */
int32_t qf_run(const qf_config *cfg, qf_result *res, float *trace, int32_t max_rows);
void    qf_struct_sizes(int32_t *out4);

#endif
