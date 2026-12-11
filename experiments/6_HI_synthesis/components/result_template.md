# $title

$scope

## Settings

$settings

## Key results

$highlights

## Best configurations

$table

Where configurations are selected, accuracy ties use configured sweep order.
Airtime, latency and counts describe each configuration,
not totals across repeated evaluations of the same images.

## Plots

$plots

## Saved data

$artifacts

## Interpretation

- Accuracy uses all classifications; undelivered results count as incorrect.
- Built-in adaptive intervals use the configured lower and upper bounds;
  fixed thresholds are single cutoffs. Greedy offloading uses budget only,
  without a confidence threshold.
- Expected-gain quality selection uses frozen training-only estimates of edge/cloud
  correctness by confidence bin, not the current image's true label or cloud prediction.
- Missed offloads are conditional on policy requests. Adaptive, greedy and expected-gain policies already
  reject images that cannot fit the airtime budget, so this rate alone cannot
  rank algorithms fairly.
- Timing and queue behavior are synthetic approximations, not hardware results.
- $selection_note
