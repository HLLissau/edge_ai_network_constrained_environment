# Distillation Temperature 2.0

## Question

Does reducing distillation temperature from 4.0 to 2.0 improve validation accuracy when all other training settings remain fixed?

The teacher's cached ImageWoof probabilities are sharp (mean top-class probability 0.97 before temperature scaling). At temperature 4.0 the mean top-class probability becomes 0.665; temperature 2.0 is expected to preserve a stronger teacher signal.

## Controlled Settings

The runner fixes the existing 224x224 student, seed 42, stratified 10% validation split, batch size 4, 120-epoch ceiling, learning rate 0.0008, weight decay 0.00001, label smoothing 0.02, no class weights, and distillation weight 0.2. Temperature 2.0 is the only experimental variable relative to the saved temperature-4.0 run.

The reference run is `gen/training_metadata_distill02_224.json` (best internal validation accuracy: 75.64%). Use the same internal validation metric to decide whether this trial merits further work. Reserved-split scoring is disabled during this experiment; keep that holdout for a final, one-time estimate after selecting a candidate.

## Run Training

From `ImageWoofTraining` in PowerShell:

```powershell
.\experiments\distill02_temperature_2\run.ps1
```

The script uses the repository `.venv`, reuses `gen/teacher_targets.npz`, and writes all outputs to `gen/experiments/distill02_temperature_2/`. It stops if that output directory already exists so a previous run cannot be silently overwritten.

To test the full 120-epoch schedule without validation-loss early stopping, use a separate output directory:

```powershell
.\experiments\distill02_temperature_2\run.ps1 -RunFullSchedule
```

This writes to `gen/experiments/distill02_temperature_2_full120/` and still selects the checkpoint with the highest internal validation accuracy. Reserved-split evaluation remains disabled.

The same runner accepts `-Temperature 4.0`; combine it with `-RunFullSchedule` to run the matched T=4 comparison into `gen/experiments/distill02_temperature_4_full120/`:

```powershell
.\experiments\distill02_temperature_2\run.ps1 -RunFullSchedule -Temperature 4.0
```

## Optional Int8 Export

After training, run from `ImageWoofTraining` in PowerShell:

```powershell
$env:IMAGEWOOF_HOST_OUTPUT_DIR = (Join-Path (Get-Location) "gen/experiments/distill02_temperature_2")
docker compose -f docker-compose.export.yml run --build --rm export
```

The `.tflite` and generated candidate firmware files stay under the experiment output directory. The live `firmware/edge` model is not changed. Compare the quantized candidate against the current model on the same internal validation set before considering a final holdout evaluation.
