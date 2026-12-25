import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from components.radio import RadioSettings
from components.timing import airtime_s


SCRIPT = Path(__file__).resolve().parents[1] / "run_experiment.py"


@pytest.mark.parametrize("size,sf,options,expected", [
    (255, 7, {"bandwidth_hz": 125000}, 0.399616),
    (11, 12, {"bandwidth_hz": 125000}, 1.155072),
    (255, 7, {"coding_rate": 8}, 0.156736),
    (255, 7, {"preamble_symbols": 12}, 0.100928),
])
def test_radio_airtime_including_low_data_rate_optimization(size, sf, options, expected):
    assert airtime_s(size, sf, **options) == pytest.approx(expected)


def test_grouped_radio_settings_reach_spawned_workers_and_saved_reports(tmp_path, hi_source):
    settings = tmp_path / "radio.json"
    settings.write_text(json.dumps({
        "Simulation_settings": {"count": 1, "workers": 2},
        "Decision_settings": {"sweep": True, "thresholds": [0, 1], "qualities": [50]},
        "Radio_settings": {
            "spreading_factor": 9, "bandwidth_hz": 125000, "coding_rate": 6,
            "preamble_symbols": 12, "duty_cycle_percent": 2.5,
            "duty_window_s": 600, "initial_budget_s": 0, "error_rate": 0,
        },
        "Output_settings": {"no_plots": True},
    }))
    output = tmp_path / "output"
    subprocess.run([
        sys.executable, str(SCRIPT), "--source", str(hi_source), "--config", str(settings), "--bandwidth-hz", "250000",
        "--output", str(output),
    ], check=True, capture_output=True, text=True, timeout=60)
    config = json.loads((output / "config.json").read_text())
    assert config["spreading_factor"] == 9
    assert config["bandwidth_hz"] == 250000
    assert config["coding_rate"] == 6
    assert config["preamble_symbols"] == 12
    assert config["duty_cycle_percent"] == 2.5
    assert config["duty_window_s"] == 600
    assert config["initial_budget_s"] == 0
    assert config["budget_capacity_s"] == 15
    assert config["budget_refill_s"] == 1.5
    radio = RadioSettings(9, 250000, 6, 12, 2.5, 600, 0)
    for path in (output / "results").glob("threshold_*"):
        summary = json.loads((path / "summary.json").read_text())
        rows = json.loads((path / "results.json").read_text())
        assert summary["edge_airtime_s"] == pytest.approx(radio.airtime_s(19))
        assert summary["receiver_airtime_s"] == pytest.approx(radio.airtime_s(11))
        assert summary["edge_budget_final_s"] == pytest.approx(1.5 - radio.airtime_s(19))
        assert rows[0]["edge_result_transfer_start_s"] == 60
        assert rows[0]["edge_budget_at_decision_s"] == 0
    report = (output / "result.md").read_text()
    assert "SF9, bandwidth 250,000 Hz, coding rate 4/6, preamble 12 symbols" in report
    assert "Duty cycle: 2.5% over 600 s" in report
    assert "0 s initially; maximum 15 s; refill 1.5 s every 60 s" in report


@pytest.mark.parametrize("options,message", [
    ({"spreading_factor": 6}, "spreading factor"),
    ({"bandwidth_hz": 100000}, "bandwidth_hz"),
    ({"coding_rate": 9}, "coding_rate"),
    ({"preamble_symbols": 5}, "preamble_symbols"),
    ({"duty_cycle_percent": 0}, "duty_cycle_percent"),
    ({"duty_cycle_percent": "nan"}, "duty_cycle_percent"),
    ({"duty_window_s": 59}, "duty_window_s"),
    ({"initial_budget_s": -1}, "initial_budget_s"),
    ({"initial_budget_s": 973}, "initial_budget_s"),
    ({"initial_budget_s": "inf"}, "initial_budget_s"),
    ({"duty_cycle_percent": 0.001, "duty_window_s": 60}, "maximum-size LoRa packet"),
])
def test_invalid_radio_or_budget_config_fails_before_output(tmp_path, options, message):
    settings = tmp_path / "invalid.json"
    settings.write_text(json.dumps({"Radio_settings": options}))
    output = tmp_path / "invalid"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--config", str(settings), "--output", str(output)],
        capture_output=True, text=True, timeout=30)
    assert result.returncode != 0
    assert message in result.stderr
    assert not output.exists()
