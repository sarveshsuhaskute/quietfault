/*
 * kernel.h - small run-to-completion kernel shared by all devices.
 *
 * timer interrupt -> starts an ADC conversion every FW_SAMPLE_TICKS
 * ADC interrupt   -> adds the sample to an accumulator
 * main loop       -> once FW_SAMPLES_PER_CONTROL samples are in: average,
 *                    run the guards, run the device state machine
 */
#ifndef QF_KERNEL_H
#define QF_KERNEL_H

#include <stdbool.h>
#include <stdint.h>

/* Timing. The build system passes these from device.yaml. */
#ifndef FW_TICK_MS
#error "FW_TICK_MS must be defined by the build"
#endif
#ifndef FW_SAMPLE_TICKS
#error "FW_SAMPLE_TICKS must be defined by the build"
#endif
#ifndef FW_SAMPLES_PER_CONTROL
#error "FW_SAMPLES_PER_CONTROL must be defined by the build"
#endif
#define FW_CONTROL_MS \
    ((uint32_t)FW_TICK_MS * (uint32_t)FW_SAMPLE_TICKS * (uint32_t)FW_SAMPLES_PER_CONTROL)

/* States that every device has. Devices may use 3..8 for their own. */
#define ST_INIT   ((uint8_t)0)
#define ST_IDLE   ((uint8_t)1)
#define ST_ACTIVE ((uint8_t)2)
#define ST_SAFE   ((uint8_t)9)

/* Error codes sent on the UART as "E<nn>". */
#define ERR_RANGE    ((uint8_t)10)
#define ERR_RATE     ((uint8_t)11)
#define ERR_STUCK    ((uint8_t)12)
#define ERR_RESPONSE ((uint8_t)13)
#define ERR_MAX_ON   ((uint8_t)14)
#define ERR_CROSS    ((uint8_t)15)
#define ERR_HIGH     ((uint8_t)20) /* built-in high reading alarm */
#define ERR_LOW      ((uint8_t)21) /* built-in low reading alarm  */
#define ERR_DOOR     ((uint8_t)22) /* door left open              */
#define ERR_OVERRUN  ((uint8_t)30) /* control step missed its slot */

/* Everything one control step gets to see. */
typedef struct {
    uint32_t now_ms;
    int32_t  value;     /* sensor value in hundredths of a unit */
    uint16_t code;      /* average ADC code                     */
    uint16_t code_min;  /* smallest sample in this step         */
    uint16_t code_max;  /* largest sample in this step          */
    bool     din;       /* debounced digital input              */
} fw_input_t;

/* ---- services for the device code ---- */
void    fw_set_state(uint8_t state);
uint8_t fw_state(void);
void    fw_set_actuator(uint8_t index, bool on);
bool    fw_actuator(uint8_t index);
void    fw_warn(uint8_t code);  /* alarm on and error code sent, keeps running   */
void    fw_trip(uint8_t code);  /* alarm on, error code, actuators off, latched  */

/* ---- implemented by each device ---- */
void app_init(void);
void app_control(const fw_input_t *in);
/* true when the two sensors contradict each other (cross-check guard) */
bool app_sensors_disagree(const fw_input_t *in);
/* true when the actuator-response check does not apply right now */
bool app_response_excused(const fw_input_t *in);

#ifdef FW_OWN_MAIN_LOOP
/* firmware with its own endless main loop; it must call hal_idle() in it */
void app_main(void);
#endif

/* ---- entry points used by main() and by the native backend ---- */
void fw_init(void);
void fw_loop(void);
bool fw_work_pending(void); /* call with interrupts disabled */

#endif
