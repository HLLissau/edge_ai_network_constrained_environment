"""Default settings and fixed protocol parameters for HI synthesis."""

from pathlib import Path

HERE = Path(__file__).resolve().parent
EXPERIMENTS = HERE.parent
DEFAULT_EDGE_RUN = (EXPERIMENTS / "3_Jpge_Edge_VS_Cloud_Accuracy" / "experiments" /
                    "imagewoof" / "exp3-20261210-113620")
DEFAULT_TIMING_BASE = EXPERIMENTS / "5_LoRa_Transfer_Timing" / "experiments" / "imagewoof"
DEFAULT_TIMING_RUNS = [DEFAULT_TIMING_BASE / name for name in
                       ("sf7-results-1perclass", "sf7-results-repeat1", "sf7-results-repeat2")]

DEFAULT_THRESHOLD = 0.941228
DEFAULT_QUALITIES = ["raw", "90", "80", "70", "60", "50", "40", "30", "20", "15"]
DEFAULT_QUALITY = "50"
DEFAULT_SEED = 42
DEFAULT_INTERVAL_S = 5.0
DEFAULT_ERROR_RATE = 0.02
DEFAULT_MAX_RETRIES = 3
DEFAULT_SPREADING_FACTOR = 7
DEFAULT_DECISION = "decisions:ThresholdDecision"
BUILTIN_PLOTTER = "plot_results"
DEFAULT_PLOTTER = BUILTIN_PLOTTER

CAPACITY_S = 972.0
REFILL_S = 5.4
PERIOD_S = 60.0

HEADER_BYTES = 11
FRAGMENT_BYTES = 244
ACK_BYTES = 11
METADATA_BYTES = 53
RESULT_PAYLOAD_OVERHEAD_BYTES = 3
MAX_RESULT_LABEL_BYTES = 63
MAX_PACKET_BYTES = 255
MIN_SPREADING_FACTOR = 7
MAX_SPREADING_FACTOR = 12
BANDWIDTH_HZ = 500_000
CODING_RATE = 5
PREAMBLE_SYMBOLS = 8
MIN_JPEG_QUALITY = 2
MAX_JPEG_QUALITY = 100

ACCURACY_Y_LIMITS = (0.8, 1.0)
OFFLOAD_RATE_Y_LIMITS = (0, 1)
