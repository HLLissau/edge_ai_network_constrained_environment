import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import matplotlib
matplotlib.use("Agg")
from matplotlib.colors import to_rgba
from matplotlib.figure import Figure
import numpy as np
import pandas as pd
import pytest
from PIL import Image

EXPERIMENT = Path(__file__).resolve().parents[1]
ROOT = EXPERIMENT.parents[1]
sys.path.insert(0, str(EXPERIMENT))
sys.path.insert(0, str(ROOT / "experiments/compare_experiments"))
sys.path.insert(0, str(ROOT / "laptop"))
import plot_results  # noqa: E402
import run_experiment  # noqa: E402
from edge_frames import make_frame, receiver_rgb  # noqa: E402
from image_metrics import decode_jpeg, psnr, ssim  # noqa: E402
from frames import model_frame, pack_rgb565_be, rgb565_round_trip, unpack_rgb565_be  # noqa: E402


def random_rgb(height, width, seed=0):
    return np.random.default_rng(seed).integers(0, 256, (height, width, 3), dtype=np.uint8)


def run_experiment1(dataset, output, qualities, settings=None):
    command = [sys.executable, str(ROOT / "experiments" / "2_Jpeg_Compression_VS_Accuracy_Laptop" / "run_experiment.py"),
               "--input", str(dataset), "--output", str(output), "--qualities", *map(str, qualities)]
    if settings is not None:
        command.extend(["--settings", str(settings)])
    subprocess.run(command, check=True)


def test_rgb565_pack_is_big_endian_and_unpack_replicates_bits():
    payload = pack_rgb565_be(np.array([[[255, 0, 0], [0, 255, 0], [0, 0, 255]]], dtype=np.uint8))
    assert payload == bytes([0xF8, 0x00, 0x07, 0xE0, 0x00, 0x1F])
    np.testing.assert_array_equal(
        unpack_rgb565_be(payload, 1, 3), [[[255, 0, 0], [0, 255, 0], [0, 0, 255]]]
    )
    with pytest.raises(ValueError, match="RGB565 pixels"):
        unpack_rgb565_be(payload, 2, 3)


def test_frames_match_previous_edge_preprocessing():
    sys.path.insert(0, str(ROOT / "experiments/legacy_Jpeg_Compression_VS_Accuracy_Edge_Model"))
    from batch_classify import prepare_image

    for size in [(320, 240), (240, 320), (500, 320)]:
        image = Image.fromarray(random_rgb(size[1], size[0]))
        frame = np.asarray(model_frame(image, 224, 224), dtype=np.float32) / 255.0
        np.testing.assert_array_equal(frame, prepare_image(image, 224, 224))
        quantised = np.asarray(rgb565_round_trip(model_frame(image, 224, 224)), dtype=np.float32) / 255.0
        np.testing.assert_array_equal(quantised, prepare_image(image, 224, 224, rgb565=True))


def test_training_utils_write_firmware_byte_order(tmp_path):
    from utils import save_rgb565_binary

    rgb = random_rgb(4, 5)
    save_rgb565_binary(tmp_path / "frame.bin", rgb)
    assert (tmp_path / "frame.bin").read_bytes() == pack_rgb565_be(rgb)


def test_training_dataset_applies_rgb565(tmp_path):
    from dataset import ImageWoofDataset

    path = tmp_path / "sample.png"
    Image.fromarray(random_rgb(240, 320)).save(path)
    tensor, _ = ImageWoofDataset([str(path)], [0], 224, 224, training=False, rgb565=True)[0]
    expected = np.asarray(rgb565_round_trip(model_frame(Image.open(path), 224, 224)), dtype=np.float32) / 255.0
    np.testing.assert_allclose(tensor.numpy().transpose(1, 2, 0), expected, atol=1e-7)
    tensor, _ = ImageWoofDataset([str(path)], [0], 224, 224, training=True, rgb565=True)[0]
    levels = np.unique(np.rint(tensor.numpy()[0] * 255).astype(int))
    assert set(levels) <= {(v << 3) | (v >> 2) for v in range(32)}


def test_teacher_cache_requires_matching_rgb565(tmp_path):
    from distillation import load_teacher_targets

    cache = tmp_path / "targets.npz"
    targets = np.full((1, 2), 0.5, dtype=np.float32)
    common = dict(image_paths=np.asarray(["a.jpg"]), class_indices=np.asarray([1, 2], dtype=np.int32),
                  height=np.asarray(224, dtype=np.int32), width=np.asarray(224, dtype=np.int32), targets=targets)
    arguments = dict(image_paths=["a.jpg"], labels=[0], class_indices=[1, 2], height=224, width=224,
                     cache_path=cache, rgb565=True)
    np.savez_compressed(cache, rgb565=np.asarray(True), **common)
    np.testing.assert_array_equal(load_teacher_targets(**arguments).numpy(), targets)
    for stale in ({}, {"rgb565": np.asarray(False)}):
        np.savez_compressed(cache, **stale, **common)
        with patch.dict(sys.modules, {"tensorflow": None}), pytest.raises(ImportError):
            load_teacher_targets(**arguments)


def test_receiver_conversion_matches_laptop_receiver():
    from src.processor import _rgb565_to_rgb_bytes

    frame = np.random.default_rng(1).integers(0, 65536, 224 * 224).astype(">u2").tobytes()
    expected = np.frombuffer(_rgb565_to_rgb_bytes(frame), dtype=np.uint8).reshape(224, 224, 3)
    np.testing.assert_array_equal(receiver_rgb(frame), expected)


def test_statistics():
    low, high = run_experiment.wilson_interval(50, 100)
    assert low < 0.5 < high


def test_quality_metrics_are_sane():
    image = random_rgb(64, 64)
    assert psnr(image, image) == float("inf")
    assert ssim(image, image) == pytest.approx(1.0)
    noisy = np.clip(image.astype(int) + 10, 0, 255).astype(np.uint8)
    error = np.mean((image.astype(float) - noisy.astype(float)) ** 2)
    assert psnr(image, noisy) == pytest.approx(10 * np.log10(255 ** 2 / error))
    assert ssim(image, noisy) < 1.0


@pytest.mark.parametrize("show", [False, True])
@pytest.mark.parametrize("edge_models", [None, ["mobilenetv2-050", "mobilenetv4-small"]])
def test_separate_plots_have_their_own_legends(tmp_path, show, edge_models):
    pd.DataFrame(
        [
            ["edge_custom-cnn_raw", "custom-cnn", None, 3929, .734, .720, .748, 100352],
            ["edge_mobilenetv2-050_raw", "mobilenetv2-050", None, 3929, .888, .878, .897, 100352],
            ["edge_mobilenetv4-small_raw", "mobilenetv4-small", None, 3929, .908, .898, .917, 100352],
            ["cloud_raw", "cloud", None, 3929, .971, .965, .976, 100352],
            ["cloud_q10", "cloud", 10, 3929, .860, .849, .871, 2732],
            ["cloud_q90", "cloud", 90, 3929, .967, .961, .972, 16259],
        ],
        columns=["Variant", "Model", "Quality", "Images", "Accuracy",
                 "AccuracyCI95Low", "AccuracyCI95High", "MeanBytes"],
    ).to_csv(tmp_path / "metrics.csv", index=False)
    (tmp_path / "metadata.json").write_text(
        json.dumps({"frame": {"width": 224, "height": 224}}), encoding="utf-8",
    )
    metrics_before = (tmp_path / "metrics.csv").read_bytes()
    plot_output = tmp_path / "mobilenets" if edge_models is not None else None
    figure_output = plot_output if plot_output is not None else tmp_path
    expected_edges = [
        ("custom-cnn", 73.4, plot_results.EDGE_COLORS[0]),
        ("mobilenetv2-050", 88.8, plot_results.EDGE_COLORS[1]),
        ("mobilenetv4-small", 90.8, plot_results.EDGE_COLORS[2]),
    ]
    if edge_models is not None:
        expected_edges = [edge for edge in expected_edges if edge[0] in edge_models]
        for filename in ("accuracy_vs_bpp.png", "accuracy_vs_quality.png"):
            (tmp_path / filename).write_bytes(b"existing plot")
    figures = {}
    savefig = Figure.savefig

    def capture_figure(figure, path, **kwargs):
        figures[Path(path).name] = figure
        savefig(figure, path, **kwargs)

    with patch.object(Figure, "savefig", capture_figure), patch.object(plot_results.plt, "show") as display:
        result = plot_results.plot_results(
            tmp_path, show=show, edge_models=edge_models, plot_output=plot_output,
        )
    assert result == figure_output / "accuracy_vs_bpp.png"
    assert set(figures) == {"accuracy_vs_bpp.png", "accuracy_vs_quality.png"}
    assert display.call_count == int(show)
    assert (tmp_path / "metrics.csv").read_bytes() == metrics_before
    if plot_output is not None:
        for filename in figures:
            assert (tmp_path / filename).read_bytes() == b"existing plot"
    for filename, figure in figures.items():
        assert len(figure.axes) == 1
        axis = figure.axes[0]
        legend = axis.get_legend()
        assert legend is not None
        assert [text.get_text() for text in legend.get_texts()] == [
            "Cloud ResNet-50",
            *[f"Edge {name}, RAW frame" for name, _, _ in expected_edges],
            "Cloud ResNet-50, RAW frame",
        ]
        colors = [to_rgba(line.get_color()) for line in axis.lines]
        assert len(set(colors)) == len(colors)
        assert colors == [
            to_rgba(plot_results.CLOUD_COLOR),
            *[to_rgba(color) for _, _, color in expected_edges],
            to_rgba(plot_results.CLOUD_RAW_COLOR),
        ]
        assert [to_rgba(line.get_color()) for line in legend.get_lines()] == colors
        np.testing.assert_allclose(axis.lines[0].get_ydata(), [96.7, 86.0])
        np.testing.assert_allclose(
            [line.get_ydata()[0] for line in axis.lines[1:]],
            [*[accuracy for _, accuracy, _ in expected_edges], 97.1],
        )
        assert len(axis.collections) == 1
        np.testing.assert_allclose(axis.collections[0].get_facecolor()[0, :3], colors[0][:3])
        assert not plot_results.plt.fignum_exists(figure.number)
        with Image.open(figure_output / filename) as image:
            image.verify()
    bpp_axis = figures["accuracy_vs_bpp.png"].axes[0]
    quality_axis = figures["accuracy_vs_quality.png"].axes[0]
    assert [to_rgba(line.get_color()) for line in bpp_axis.lines] == [
        to_rgba(line.get_color()) for line in quality_axis.lines
    ]
    assert bpp_axis.get_xscale() == "log"
    assert bpp_axis.get_xlabel() == "Mean achieved bits per pixel (log scale)"
    assert not bpp_axis.xaxis_inverted()
    np.testing.assert_allclose(bpp_axis.lines[0].get_xdata(), np.array([16259, 2732]) * 8 / (224 * 224))
    assert quality_axis.get_xscale() == "linear"
    assert quality_axis.get_xlabel() == "JPEG quality"
    assert quality_axis.xaxis_inverted()
    np.testing.assert_array_equal(quality_axis.lines[0].get_xdata(), [90, 10])


@pytest.mark.parametrize(
    "edge_models, message",
    [
        ([], "Select at least one edge model"),
        (["missing"], "Unknown edge models: missing"),
        (["mobilenetv2-050", "missing"], "Unknown edge models: missing"),
    ],
)
def test_plot_rejects_invalid_edge_selection(tmp_path, edge_models, message):
    pd.DataFrame(
        [{"Variant": "edge_mobilenetv2-050_raw", "Model": "mobilenetv2-050"}],
    ).to_csv(tmp_path / "metrics.csv", index=False)
    plot_output = tmp_path / "plots"
    with pytest.raises(ValueError, match=message):
        plot_results.plot_results(tmp_path, edge_models=edge_models, plot_output=plot_output)
    assert not plot_output.exists()


def test_end_to_end(tmp_path):
    dataset = tmp_path / "input"
    for index, (_, synset, _) in enumerate(run_experiment.IMAGEWOOF_CLASSES):
        folder = dataset / synset
        folder.mkdir(parents=True)
        Image.fromarray(random_rgb(240, 320, index)).save(folder / f"ILSVRC2012_val_{index}.JPEG")
        Image.fromarray(random_rgb(320, 240, index + 50)).save(folder / f"{synset}_{index}.JPEG")
    output = tmp_path / "output"
    source = tmp_path / "old-experiment"
    run_experiment1(dataset, source, [90, 10])
    source = source.rename(tmp_path / "moved-experiment")
    arguments = ["run_experiment", "--input", str(dataset), "--output", str(output), "--limit-per-class", "2",
                 "--experiment2", str(source), "--qualities", "90", "10", "--keep-jpeg", "--threads", "2",
                 "--desktop-emulation",
                 "--edge-model", f"custom-cnn={run_experiment.DEFAULT_MODEL}",
                 "--edge-config", f"custom-cnn={run_experiment.DEFAULT_CONFIG}",
                 "--edge-model", f"mobile-test={run_experiment.DEFAULT_MODEL}"]
    with patch.object(sys, "argv", arguments), \
         patch("image_metrics.add_fidelity", side_effect=AssertionError("Fidelity must run separately")):
        run_experiment.main()
    metrics = pd.read_csv(output / "metrics.csv")
    assert metrics["Variant"].tolist() == [
        "edge_custom-cnn_raw", "edge_mobile-test_raw", "cloud_raw", "cloud_q90", "cloud_q10"
    ]
    assert (metrics["Images"] == 20).all()
    assert (metrics["IlsvrcValImages"] == 10).all()
    assert metrics.loc[0, "MeanBytes"] == 224 * 224 * 2
    assert metrics.loc[0, "MeanFragments"] == np.ceil(224 * 224 * 2 / 244)
    assert not any(name.startswith("McNemarPValue") for name in metrics.columns)
    assert metrics.loc[3, "MeanBytes"] < metrics.loc[2, "MeanBytes"]
    assert metrics.loc[3, "MeanBpp"] == pytest.approx(metrics.loc[3, "MeanBytes"] * 8 / (224 * 224))
    assert metrics.loc[4, "MeanBpp"] == pytest.approx(metrics.loc[4, "MeanBytes"] * 8 / (224 * 224))
    assert metrics.loc[:2, "MeanBpp"].isna().all()
    assert "MeanPSNR" not in metrics and "MeanSSIM" not in metrics
    records_before = json.loads((output / "results" / "cloud_q10.json").read_text())
    assert all("psnr" not in record and "ssim" not in record for record in records_before)
    edge_before = (output / "results" / "edge_custom-cnn_raw.json").read_bytes()
    fidelity_command = [sys.executable, str(EXPERIMENT / "image_metrics.py"), "--source", str(output)]
    subprocess.run(fidelity_command, check=True, capture_output=True, text=True)
    metrics_after = pd.read_csv(output / "metrics.csv")
    pd.testing.assert_frame_equal(metrics_after[metrics.columns], metrics)
    assert (output / "results" / "edge_custom-cnn_raw.json").read_bytes() == edge_before
    metrics = metrics_after
    assert metrics.loc[:2, ["MeanPSNR", "MeanSSIM"]].isna().all().all()
    assert metrics.loc[3, "MeanPSNR"] > metrics.loc[4, "MeanPSNR"] > 0
    assert 1 > metrics.loc[3, "MeanSSIM"] > metrics.loc[4, "MeanSSIM"] > 0
    records = json.loads((output / "results/cloud_q10.json").read_text())
    assert len(records) == 20 and len(records[0]["scores"]) == 10
    jpeg = next((output / "jpeg" / "quality_10").rglob("*.jpg"))
    record = next(r for r in records if Path(r["image"]).stem == jpeg.stem)
    reference = receiver_rgb(make_frame(Path(record["image"])))
    assert record["psnr"] == pytest.approx(psnr(reference, decode_jpeg(jpeg.read_bytes())))
    assert record["ssim"] == pytest.approx(ssim(reference, decode_jpeg(jpeg.read_bytes())))
    assert [{key: value for key, value in row.items() if key not in ("psnr", "ssim")}
            for row in records] == records_before
    assert len(list((output / "jpeg").rglob("*.jpg"))) == 40
    experiment1_records = json.loads((source / "results" / "quality_10.json").read_text())
    source_record = next(r for r in experiment1_records if Path(r["image"]).stem == jpeg.stem)
    assert record["prediction"] == source_record["prediction"]
    assert record["scores"] == {p["label"]: p["probability"] for p in source_record["top_predictions"]}
    old_jpeg = Path(source_record["image"])
    source_jpeg = source / "compressed" / "quality_10" / old_jpeg.parent.name / old_jpeg.name
    assert jpeg.read_bytes() == source_jpeg.read_bytes()
    subprocess.run(fidelity_command, check=True, capture_output=True, text=True)
    pd.testing.assert_frame_equal(pd.read_csv(output / "metrics.csv"), metrics)
    source_jpeg.write_bytes(source_jpeg.read_bytes() + b"changed")
    rejected = subprocess.run(fidelity_command, capture_output=True, text=True)
    assert rejected.returncode != 0 and "JPEG differs" in rejected.stderr
    source_jpeg.write_bytes(jpeg.read_bytes())
    original_image = Path(record["image"])
    original_bytes = original_image.read_bytes()
    Image.new("RGB", (240, 320), "red").save(original_image)
    rejected = subprocess.run(fidelity_command, capture_output=True, text=True)
    assert rejected.returncode != 0 and "Frame differs" in rejected.stderr
    original_image.write_bytes(original_bytes)
    metadata = json.loads((output / "metadata.json").read_text())
    assert metadata["experiment2"] == metadata["experiment1"] == str(source.resolve())
    assert metadata["frame"]["raw_bytes"] == 100352
    assert len(metadata["edge_models"]) == 2
    assert metadata["edge_models"][0]["input_shape"][-2:] == [224, 224]
    assert metadata["edge_models"][0]["config"] == str(run_experiment.DEFAULT_CONFIG.resolve())
    assert not (output / "accuracy_vs_bpp.png").exists()

    class FakeDeviceModel:
        def __init__(self):
            self.info = run_experiment.edge_device.DeviceInfo(100352, 123, 456, 10)
            self.timings = []
            self.logits = []

        def predict(self, frame):
            self.timings.append((100, 200))
            self.logits.append([0.0] * len(run_experiment.BREEDS))
            return run_experiment.BREEDS[0], [0.1] * len(run_experiment.BREEDS)

        def close(self):
            pass

    device_output = tmp_path / "device-output"
    device_args = ["run_experiment", "--input", str(dataset), "--output", str(device_output),
                   "--experiment2", str(source), "--limit-per-class", "1", "--qualities", "10",
                   "--edge-device", "COM_TEST"]
    with patch.object(sys, "argv", device_args), \
         patch.object(run_experiment.DeviceEdgeModel, "connect", return_value=FakeDeviceModel()) as connect:
        run_experiment.main()
    assert connect.call_args.args[0] == "COM_TEST"
    assert pd.read_csv(device_output / "metrics.csv").iloc[0]["Backend"] == "device"
    device_record = json.loads((device_output / "results" / "edge_raw.json").read_text())[0]
    assert len(device_record["logits"]) == len(device_record["probabilities"]) == 10


def test_custom_two_class_models_end_to_end(tmp_path):
    import tensorflow as tf

    dataset = tmp_path / "input"
    for folder in ("cats", "dogs"):
        (dataset / folder).mkdir(parents=True)
        Image.new("RGB", (20, 20), (200, 30, 0)).save(dataset / folder / "sample.png")
    cloud_path = tmp_path / "cloud.keras"
    cloud = tf.keras.Sequential([
        tf.keras.layers.Input(shape=(224, 224, 3)),
        tf.keras.layers.GlobalAveragePooling2D(),
        tf.keras.layers.Dense(2),
    ])
    cloud.save(cloud_path)

    class EdgeModule(tf.Module):
        @tf.function(input_signature=[tf.TensorSpec((1, 3, 224, 224), tf.float32)])
        def infer(self, frame):
            channels = tf.reduce_mean(frame, axis=(2, 3))
            return channels[:, :2]

    module = EdgeModule()
    converter = tf.lite.TFLiteConverter.from_concrete_functions(
        [module.infer.get_concrete_function()], module
    )
    edge_path = tmp_path / "edge.tflite"
    edge_path.write_bytes(converter.convert())
    edge_config = tmp_path / "edge.json"
    edge_config.write_text(json.dumps({
        "class_names": ["cat", "dog"], "input_width": 224, "input_height": 224, "rgb565": True,
    }), encoding="utf-8")
    settings_path = tmp_path / "settings.json"
    settings_path.write_text(json.dumps({
        "schema_version": 3, "profile": "two_classes", "dataset": str(dataset),
        "classes": [{"folder": "cats", "name": "cat"}, {"folder": "dogs", "name": "dog"}],
        "edge": {"model": str(edge_path), "config": str(edge_config)},
        "cloud": {"type": "keras", "model": str(cloud_path), "preprocessing": "unit_range", "output": "logits"},
        "experiments": {"jpeg_accuracy": {"qualities": [10]}},
    }), encoding="utf-8")
    output = tmp_path / "output"
    source = tmp_path / "experiment1"
    run_experiment1(dataset, source, [10], settings_path)
    with patch.object(sys, "argv", ["run_experiment", "--settings", str(settings_path), "--output", str(output),
                                   "--experiment1", str(source), "--qualities", "10", "--threads", "1",
                                   "--desktop-emulation"]):
        run_experiment.main()
    metadata = json.loads((output / "metadata.json").read_text())
    assert metadata["cloud"]["class_names"] == ["cat", "dog"]
    assert metadata["edge_models"][0]["input_shape"] == [1, 3, 224, 224]
    for variant in ("edge_raw", "cloud_raw", "cloud_q10"):
        records = json.loads((output / "results" / f"{variant}.json").read_text())
        assert {record["true_label"] for record in records} == {"cat", "dog"}
        assert all(set(record["scores"]) == {"cat", "dog"} for record in records)

    arguments = ["run_experiment", "--settings", str(settings_path), "--output", str(tmp_path / "bad"),
                 "--experiment1", str(source), "--qualities", "10", "--desktop-emulation"]
    jpeg = source / "compressed" / "quality_10" / "cats" / "sample.jpg"
    original = jpeg.read_bytes()
    jpeg.write_bytes(original + b"changed")
    with patch.object(sys, "argv", arguments), patch.object(run_experiment, "run_edge_model") as edge:
        with pytest.raises(ValueError, match="JPEG differs"):
            run_experiment.main()
        edge.assert_not_called()
    jpeg.write_bytes(original)
    predictions = source / "results" / "quality_10.json"
    original_predictions = predictions.read_bytes()
    predictions.write_bytes(original_predictions + b" ")
    with patch.object(sys, "argv", arguments), patch.object(run_experiment, "run_edge_model") as edge:
        with pytest.raises(ValueError, match="predictions have changed"):
            run_experiment.main()
        edge.assert_not_called()
    predictions.write_bytes(original_predictions)
    Image.new("RGB", (20, 20), (0, 200, 30)).save(dataset / "cats" / "sample.png")
    with patch.object(sys, "argv", arguments), patch.object(run_experiment, "run_edge_model") as edge:
        with pytest.raises(ValueError, match="Frame differs"):
            run_experiment.main()
        edge.assert_not_called()


def test_invalid_arguments():
    with patch.object(sys, "argv", ["run_experiment", "--qualities", "1"]), pytest.raises(SystemExit):
        run_experiment.main()


def test_unknown_class(tmp_path):
    (tmp_path / "unknown").mkdir()
    Image.new("RGB", (5, 5)).save(tmp_path / "unknown/a.jpg")
    with pytest.raises(ValueError, match="Unknown class"):
        run_experiment.discover_samples(tmp_path)
