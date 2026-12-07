#include "lora_duty_budget.h"

#include <assert.h>
#include <stdio.h>

#define SECOND_US 1000000LL

static int64_t airtime_us(uint8_t spreading_factor, size_t payload_bytes)
{
    return lora_profile_airtime_us(spreading_factor, LORA_PROFILE_BANDWIDTH_HZ, LORA_PROFILE_CODING_RATE,
                                   LORA_PROFILE_PREAMBLE_LENGTH, payload_bytes);
}

static lora_duty_budget_t fresh(void)
{
    lora_duty_budget_t budget;
    lora_duty_budget_init(&budget, LORA_PROFILE_DUTY_CYCLE_PERCENT, LORA_DUTY_WINDOW_S,
                          LORA_DUTY_REFILL_PERIOD_S, 0);
    return budget;
}

int main(void)
{
    // Defaults: 9% of 3 h starts full, 5.4 s returned every minute.
    lora_duty_budget_t budget = fresh();
    assert(budget.capacity_us == 972 * SECOND_US);
    assert(budget.refill_us == 5400000 && budget.period_us == 60 * SECOND_US);
    lora_duty_budget_init(&budget, 9, 3600, 60, 0);
    assert(budget.capacity_us == 324 * SECOND_US && budget.refill_us == 5400000);

    // A full SF12 RAW image (412 fragments of 255 bytes, each ACKed) plus its metadata
    // leaves at once; the bridge's ACKs fit its own budget too.
    budget = fresh();
    lora_duty_budget_t ack_budget = fresh();
    int64_t now = 0;
    for (int fragment = 0; fragment < 412; ++fragment) {
        assert(lora_duty_budget_wait_us(&budget, airtime_us(12, 255), now) == 0);
        now += airtime_us(12, 255);
        lora_duty_budget_charge(&budget, airtime_us(12, 255), now);
        assert(lora_duty_budget_wait_us(&ack_budget, airtime_us(12, 11), now) == 0);
        now += airtime_us(12, 11);
        lora_duty_budget_charge(&ack_budget, airtime_us(12, 11), now);
    }
    assert(lora_duty_budget_wait_us(&budget, airtime_us(12, 53), now) == 0);

    // Exhausted: blocks until the next refill boundary, which returns refill_us.
    budget = fresh();
    lora_duty_budget_charge(&budget, budget.capacity_us, 1 * SECOND_US);
    assert(lora_duty_budget_available_us(&budget, 1 * SECOND_US) == 0);
    assert(lora_duty_budget_wait_us(&budget, airtime_us(7, 255), 1 * SECOND_US) == 59 * SECOND_US);
    assert(lora_duty_budget_wait_us(&budget, airtime_us(7, 255), 60 * SECOND_US - 1) == 1);
    assert(lora_duty_budget_wait_us(&budget, airtime_us(7, 255), 60 * SECOND_US) == 0);
    assert(lora_duty_budget_available_us(&budget, 60 * SECOND_US) == budget.refill_us);
    // Needing more than one refill waits for several boundaries.
    assert(lora_duty_budget_wait_us(&budget, 11 * SECOND_US, 1 * SECOND_US) == 179 * SECOND_US);
    // Refills accumulate only up to the capacity.
    assert(lora_duty_budget_available_us(&budget, 10 * 3600 * SECOND_US) == budget.capacity_us);

    // A TX timeout charged in full can overdraw the budget.
    budget = fresh();
    lora_duty_budget_charge(&budget, budget.capacity_us - SECOND_US, 0);
    lora_duty_budget_charge(&budget, 12 * SECOND_US, 12 * SECOND_US);
    assert(budget.budget_us == -11 * SECOND_US);
    assert(lora_duty_budget_wait_us(&budget, airtime_us(7, 11), 12 * SECOND_US) == 168 * SECOND_US);

    // 0% and 100% disable the limit.
    lora_duty_budget_init(&budget, 0, LORA_DUTY_WINDOW_S, LORA_DUTY_REFILL_PERIOD_S, 0);
    lora_duty_budget_charge(&budget, 3600 * SECOND_US, 0);
    assert(lora_duty_budget_wait_us(&budget, airtime_us(12, 255), 0) == 0);
    lora_duty_budget_init(&budget, 100, LORA_DUTY_WINDOW_S, LORA_DUTY_REFILL_PERIOD_S, 0);
    assert(lora_duty_budget_wait_us(&budget, airtime_us(12, 255), 0) == 0);

    // A greedy sender gets the initial budget plus the refills, never more than one packet extra.
    for (uint8_t sf = 7; sf <= 12; ++sf) {
        budget = fresh();
        const int64_t packet = airtime_us(sf, 255);
        const int64_t horizon = 10 * 3600 * SECOND_US;
        int64_t total = 0;
        now = 0;
        for (;;) {
            now += lora_duty_budget_wait_us(&budget, packet, now);
            if (now >= horizon) {
                break;
            }
            now += packet;
            lora_duty_budget_charge(&budget, packet, now);
            total += packet;
        }
        const int64_t allowance = budget.capacity_us + (horizon / budget.period_us) * budget.refill_us;
        assert(total <= allowance + packet);
        assert(total >= allowance - budget.refill_us - packet);
    }

    puts("LoRa duty-cycle budget tests passed");
    return 0;
}
