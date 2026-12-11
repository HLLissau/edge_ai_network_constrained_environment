# $title

$scope

## Settings

$settings

## Key results

$highlights

## Best configurations

$table

Ties in accuracy select the first configuration in the configured sweep order,
matching the plots. Airtime, latency and counts describe each configuration,
not totals across repeated evaluations of the same images.

## Plots

$plots

## Saved data

$artifacts

## Interpretation

- Accuracy uses all classifications; undelivered results count as incorrect.
- Built-in adaptive intervals use the configured lower and upper bounds;
  fixed thresholds are single cutoffs.
- Missed offloads are conditional on policy requests. Adaptive policies already
  reject images that cannot fit the airtime budget, so this rate alone cannot
  rank algorithms fairly.
- Timing and queue behavior are synthetic approximations, not hardware results.
- Settings were selected on this evaluation set and seed. Small differences
  require repeated seeds and held-out evaluation before claiming superiority.
