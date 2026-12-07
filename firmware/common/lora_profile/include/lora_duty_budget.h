#pragma once

// Airtime budget for the TX duty-cycle limit.
//
// The budget holds duty% of the window (9% of 3 h = 972 s by default) and starts full at
// init. Every transmission spends its airtime. Once per refill period (60 s) budget is
// returned at the long-term duty rate (capacity * period / window = 5.4 s), capped at the
// capacity. A packet may start only when the budget covers its airtime, so bursts up to
// the capacity are sent back to back. The long-term average stays at duty%, but a burst
// can exceed duty% within any shorter window, including a single hour.
//
// Include "sdkconfig.h" before this header to use CONFIG_LORA_DUTY_WINDOW_MIN and
// CONFIG_LORA_DUTY_REFILL_PERIOD_S (common/lora_profile/Kconfig).

#include <stdint.h>

#include "lora_profile.h"

#ifdef CONFIG_LORA_DUTY_WINDOW_MIN
#define LORA_DUTY_WINDOW_S (CONFIG_LORA_DUTY_WINDOW_MIN * 60)
#else
#define LORA_DUTY_WINDOW_S LORA_PROFILE_DUTY_WINDOW_S
#endif
#ifdef CONFIG_LORA_DUTY_REFILL_PERIOD_S
#define LORA_DUTY_REFILL_PERIOD_S CONFIG_LORA_DUTY_REFILL_PERIOD_S
#else
#define LORA_DUTY_REFILL_PERIOD_S LORA_PROFILE_DUTY_REFILL_PERIOD_S
#endif

typedef struct {
    int64_t capacity_us;     // 0 disables the limit
    int64_t refill_us;       // returned once per period
    int64_t period_us;
    int64_t budget_us;       // negative after an overrun, e.g. a TX timeout charged in full
    int64_t last_refill_us;  // refill boundaries are last_refill_us + n * period_us
} lora_duty_budget_t;

static inline void lora_duty_budget_init(lora_duty_budget_t *budget, uint8_t duty_percent,
                                         uint32_t window_s, uint32_t period_s, int64_t now_us)
{
    *budget = (lora_duty_budget_t){0};
    if (duty_percent == 0 || duty_percent >= 100 || window_s == 0 || period_s == 0 ||
        period_s > window_s) {
        return;
    }
    budget->capacity_us = (int64_t)window_s * 1000000 * duty_percent / 100;
    budget->refill_us = budget->capacity_us * period_s / window_s;
    budget->period_us = (int64_t)period_s * 1000000;
    budget->budget_us = budget->capacity_us;
    budget->last_refill_us = now_us;
}

static inline int64_t lora_duty_budget_elapsed_periods(const lora_duty_budget_t *budget, int64_t now_us)
{
    return now_us > budget->last_refill_us ? (now_us - budget->last_refill_us) / budget->period_us : 0;
}

// Budget available at now_us, including refills due by then.
static inline int64_t lora_duty_budget_available_us(const lora_duty_budget_t *budget, int64_t now_us)
{
    if (budget->capacity_us == 0) {
        return 0;
    }
    const int64_t periods = lora_duty_budget_elapsed_periods(budget, now_us);
    const int64_t missing = budget->capacity_us - budget->budget_us;
    if (missing <= 0 || periods >= (missing + budget->refill_us - 1) / budget->refill_us) {
        return budget->capacity_us;
    }
    return budget->budget_us + periods * budget->refill_us;
}

// Time until a packet with this airtime may start; 0 when it may start now or the limit is off.
static inline int64_t lora_duty_budget_wait_us(const lora_duty_budget_t *budget, int64_t airtime_us,
                                               int64_t now_us)
{
    if (budget->capacity_us == 0) {
        return 0;
    }
    const int64_t needed = airtime_us < budget->capacity_us ? airtime_us : budget->capacity_us;
    const int64_t available = lora_duty_budget_available_us(budget, now_us);
    if (available >= needed) {
        return 0;
    }
    const int64_t periods = lora_duty_budget_elapsed_periods(budget, now_us);
    const int64_t more = (needed - available + budget->refill_us - 1) / budget->refill_us;
    return budget->last_refill_us + (periods + more) * budget->period_us - now_us;
}

// Applies refills due by now_us, then spends the airtime of a finished transmission.
static inline void lora_duty_budget_charge(lora_duty_budget_t *budget, int64_t airtime_us, int64_t now_us)
{
    if (budget->capacity_us == 0) {
        return;
    }
    const int64_t periods = lora_duty_budget_elapsed_periods(budget, now_us);
    budget->budget_us = lora_duty_budget_available_us(budget, now_us) - airtime_us;
    budget->last_refill_us += periods * budget->period_us;
}
