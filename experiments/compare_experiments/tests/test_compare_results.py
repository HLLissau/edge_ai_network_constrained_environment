import csv
import json
import sys
from pathlib import Path
from unittest.mock import patch

import matplotlib
matplotlib.use("Agg")
import pandas as pd
import numpy as np
import pytest
from matplotlib.figure import Figure

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import compare_results  # noqa: E402
import plot_results as plots  # noqa: E402


def write_run(root, variants, dataset="/data", frame_format="RGB565 big-endian"):
    root.mkdir()
    (root / "results").mkdir()
    metadata = {
        "dataset": dataset, "frame": {"width": 224, "height": 224, "format": frame_format,
                                      "definition": "same frames"},
        "cloud": {"model": "ResNet-50"},
    }
    (root / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    rows = []
    for name, quality, records in variants:
        rows.append({"Variant": name, "Model": "edge" if name.startswith("edge_") else "cloud",
                     "Quality": quality, "Images": len(records)})
        (root / "results" / f"{name}.json").write_text(json.dumps(records), encoding="utf-8")
    pd.DataFrame(rows).to_csv(root / "metrics.csv", index=False)


def record(name, prediction, label="dog", size=100):
    return {"image": f"/data/{name}", "true_label": label, "prediction": prediction, "size_bytes": size}


def inputs(tmp_path):
    exp3, ai = tmp_path / "exp3", tmp_path / "ai"
    write_run(exp3, [
        ("edge_raw", None, [record("a", "dog"), record("b", "cat"), record("c", "cat")]),
        ("cloud_raw", None, [record("a", "dog"), record("b", "dog"), record("c", "cat")]),
        ("cloud_q10", 10, [record("a", "cat"), record("b", "dog"), record("c", "dog")]),
    ])
    write_run(ai, [
        ("jpegai_bpp8", None, [record("b", "cat", size=8), record("a", "dog", size=12)]),
        ("jpegai_q10", 10, [record("a", "dog", size=90), record("b", "dog", size=110)]),
    ])
    return exp3, ai


def test_compare_uses_intersection_and_pairs_by_image_not_order(tmp_path):
    exp3, ai = inputs(tmp_path)
    output = tmp_path / "output"
    compare_results.compare(exp3, ai, output)
    metrics = pd.read_csv(output / "metrics.csv").set_index("Variant")
    assert (metrics["Images"] == 2).all()
    assert metrics.loc["edge_raw", "Accuracy"] == 0.5
    assert metrics.loc["cloud_q10", "Accuracy"] == 0.5
    assert metrics.loc["jpegai_bpp8", "MeanBytes"] == 10
    assert metrics.loc["jpegai_bpp8", "MeanBpp"] == pytest.approx(10 * 8 / (224 * 224))
    assert pd.isna(metrics.loc["edge_raw", "MeanBpp"])
    assert metrics.loc["jpegai_bpp8", "QualityUnits"] == "target bpp"
    assert metrics.loc["jpegai_bpp8", "Quality"] == 0.08
    assert metrics.loc["jpegai_q10", "QualityUnits"] == "matched jpge quality (per-image target)"
    assert metrics.loc["cloud_q10", "QualityUnits"] == "jpge quality"
    with (output / "paired_statistics.csv").open(newline="", encoding="utf-8") as handle:
        pairs = list(csv.DictReader(handle))
    pair = next(p for p in pairs if p["VariantA"] == "cloud_q10" and p["VariantB"] == "jpegai_bpp8")
    assert (pair["Images"], pair["OnlyACorrect"], pair["OnlyBCorrect"]) == ("2", "1", "1")
    assert float(pair["McNemarPValue"]) == 1
    assert json.loads((output / "metadata.json").read_text())["matched_images"] == 2
    assert (output / "accuracy_vs_bpp.png").is_file()
    assert (output / "accuracy_vs_quality.png").is_file()


def test_plots_use_achieved_bpp_and_frame_dimensions_for_accuracy_and_fidelity(tmp_path):
    exp3, ai = inputs(tmp_path)
    output = tmp_path / "output"
    compare_results.compare(exp3, ai, output)
    metadata = json.loads((output / "metadata.json").read_text())
    metadata["frame"].update(width=320, height=240)
    (output / "metadata.json").write_text(json.dumps(metadata))
    metrics = pd.read_csv(output / "metrics.csv")
    metrics["MeanBpp"] = 999
    metrics["MeanPSNR"] = 30
    metrics["MeanSSIM"] = 0.9
    metrics.to_csv(output / "metrics.csv", index=False)
    figures = {}
    savefig = Figure.savefig

    def capture(figure, path, **kwargs):
        figures[Path(path).name] = figure
        savefig(figure, path, **kwargs)

    with patch.object(Figure, "savefig", capture):
        plots.plot_results(output)
    axis = figures["accuracy_vs_bpp.png"].axes[0]
    np.testing.assert_allclose(axis.lines[0].get_xdata(), [100 * 8 / (320 * 240)])
    np.testing.assert_allclose(axis.lines[1].get_xdata(), np.array([10, 100]) * 8 / (320 * 240))
    assert axis.get_xlabel() == "Mean achieved bits per pixel (log scale)"
    assert "JPEG AI, fixed target bpp" in [
        text.get_text() for text in axis.get_legend().get_texts()
    ]
    assert "320x240" in figures["accuracy_vs_bpp.png"]._suptitle.get_text()
    assert figures["accuracy_vs_quality.png"].axes[0].get_xlabel() == "JPEG quality"
    fidelity = figures["fidelity_vs_bpp.png"]
    raw_bpp = metrics.set_index("Variant").loc["cloud_raw", "MeanBytes"] * 8 / (320 * 240)
    for fidelity_axis in fidelity.axes:
        np.testing.assert_allclose(fidelity_axis.lines[0].get_xdata(), [raw_bpp, raw_bpp])
        np.testing.assert_allclose(fidelity_axis.lines[2].get_xdata(), axis.lines[1].get_xdata())
        assert fidelity_axis.get_xlabel() == axis.get_xlabel()
        assert fidelity_axis.lines[3].get_marker() == "s"
    assert [a.get_ylabel() for a in fidelity.axes] == ["PSNR (dB)", "SSIM"]
    np.testing.assert_allclose(fidelity.axes[1].lines[-1].get_xydata(), [[raw_bpp, 1.0]])
    assert "PSNR = ∞" in fidelity.axes[0].texts[0].get_text()
    assert any("How to read" in text.get_text() for text in fidelity.texts)


def test_fidelity_uses_common_images_and_requires_every_compressed_variant(tmp_path):
    exp3, ai = inputs(tmp_path)
    for path, scores in (
        (exp3 / "results" / "cloud_q10.json", {"a": (30, 0.9), "b": (None, 1.0), "c": (10, 0.1)}),
        (ai / "results" / "jpegai_bpp8.json", {"a": (34, 0.8), "b": (36, 0.6)}),
    ):
        records = json.loads(path.read_text())
        for item in records:
            item["psnr"], item["ssim"] = scores[Path(item["image"]).name]
        path.write_text(json.dumps(records))
    compare_results.compare(exp3, ai, tmp_path / "partial")
    assert "MeanPSNR" not in pd.read_csv(tmp_path / "partial" / "metrics.csv").columns

    path = ai / "results" / "jpegai_q10.json"
    records = json.loads(path.read_text())
    for item in records:
        item["psnr"], item["ssim"] = 20, 0.5
    path.write_text(json.dumps(records))
    metadata = json.loads((exp3 / "metadata.json").read_text())
    metadata["cloud"]["model"] = "Keras ConvNeXtTiny ImageNet weights, output restricted to 10 classes"
    for run in (exp3, ai):
        (run / "metadata.json").write_text(json.dumps(metadata))
    figures = {}
    savefig = Figure.savefig

    def capture(figure, target, **kwargs):
        figures[Path(target).name] = figure
        savefig(figure, target, **kwargs)

    with patch.object(Figure, "savefig", capture):
        compare_results.compare(exp3, ai, tmp_path / "full")
    metrics = pd.read_csv(tmp_path / "full" / "metrics.csv").set_index("Variant")
    assert metrics.loc["cloud_q10", ["MeanPSNR", "MeanSSIM"]].tolist() == pytest.approx([30, 0.95])
    assert metrics.loc["jpegai_bpp8", ["MeanPSNR", "MeanSSIM"]].tolist() == pytest.approx([35, 0.7])
    assert metrics.loc[["edge_raw", "cloud_raw"], "MeanPSNR"].isna().all()
    labels = [text.get_text() for text in figures["accuracy_vs_bpp.png"].axes[0].get_legend().get_texts()]
    assert "Cloud ConvNeXtTiny" in labels
    assert "fidelity_vs_bpp.png" in figures


def test_max_bpp_limits_compressed_points_and_moves_raw_reference(tmp_path):
    exp3, ai = inputs(tmp_path)
    output = tmp_path / "output"
    compare_results.compare(exp3, ai, output)
    metrics = pd.read_csv(output / "metrics.csv")
    metrics["MeanPSNR"], metrics["MeanSSIM"] = 30, 0.9
    metrics.to_csv(output / "metrics.csv", index=False)
    figures = {}
    savefig = Figure.savefig

    def capture(figure, path, **kwargs):
        figures[Path(path).name] = figure
        savefig(figure, path, **kwargs)

    limit = 50 * 8 / (224 * 224)
    with patch.object(Figure, "savefig", capture):
        plots.plot_results(output, plot_output=tmp_path / "zoom", max_bpp=limit)
    axis = figures["accuracy_vs_bpp.png"].axes[0]
    assert len(axis.lines[0].get_xdata()) == 0
    np.testing.assert_allclose(axis.lines[1].get_xdata(), [10 * 8 / (224 * 224)])
    ssim_axis = figures["fidelity_vs_bpp.png"].axes[1]
    assert max(max(line.get_xdata()) for line in ssim_axis.lines if len(line.get_xdata())) <= 1
    assert "SSIM = 1" in ssim_axis.get_legend().get_texts()[-1].get_text()
    with pytest.raises(ValueError, match="No compressed variants"):
        plots.plot_results(output, plot_output=tmp_path / "empty", max_bpp=1e-6)


def test_legacy_frame_metadata_warns_and_invalid_dimensions_fail(tmp_path):
    exp3, ai = inputs(tmp_path)
    output = tmp_path / "output"
    compare_results.compare(exp3, ai, output)
    metadata = json.loads((output / "metadata.json").read_text())
    del metadata["frame"]
    (output / "metadata.json").write_text(json.dumps(metadata))
    with pytest.warns(UserWarning, match="legacy 224x224"):
        plots.plot_results(output)
    metadata["frame"] = {"width": 0, "height": 224}
    (output / "metadata.json").write_text(json.dumps(metadata))
    with pytest.raises(ValueError, match="positive integers"):
        plots.plot_results(output)


def test_cli_rejects_input_as_output_without_modifying_input(tmp_path):
    exp3, ai = inputs(tmp_path)
    with pytest.raises(SystemExit):
        compare_results.main(["--experiment3", str(exp3), "--jpeg-ai", str(ai), "--output", str(exp3)])
    assert not (exp3 / "settings.json").exists()


def test_incompatible_or_unmatched_inputs_fail(tmp_path):
    exp3, ai = inputs(tmp_path)
    meta = json.loads((ai / "metadata.json").read_text())
    meta["frame"]["width"] = 320
    (ai / "metadata.json").write_text(json.dumps(meta))
    with pytest.raises(ValueError, match="Incompatible frame width"):
        compare_results.compare(exp3, ai, tmp_path / "output")
    meta["frame"]["width"] = 224
    (ai / "metadata.json").write_text(json.dumps(meta))
    path = ai / "results" / "jpegai_bpp8.json"
    records = json.loads(path.read_text())
    for i, item in enumerate(records):
        item["image"] = f"/data/other{i}"
    path.write_text(json.dumps(records))
    with pytest.raises(ValueError, match="No common images"):
        compare_results.compare(exp3, ai, tmp_path / "output")


def test_custom_cloud_identity_must_match(tmp_path):
    exp3, ai = inputs(tmp_path)
    for directory, digest in ((exp3, "a" * 64), (ai, "b" * 64)):
        path = directory / "metadata.json"
        meta = json.loads(path.read_text())
        meta["cloud"] = {
            "model": "Keras classifier", "model_sha256": digest,
            "class_names": ["dog", "cat"], "preprocessing": "unit_range", "output": "logits",
        }
        path.write_text(json.dumps(meta))
    with pytest.raises(ValueError, match="cloud model identity"):
        compare_results.compare(exp3, ai, tmp_path / "output")
    path = ai / "metadata.json"
    meta = json.loads(path.read_text())
    meta["cloud"]["model_sha256"] = "a" * 64
    path.write_text(json.dumps(meta))
    compare_results.compare(exp3, ai, tmp_path / "output")
    comparison = json.loads((tmp_path / "output" / "metadata.json").read_text())
    assert comparison["cloud"]["model_sha256"] == "a" * 64


def test_legacy_and_configured_imagewoof_identity_can_be_compared(tmp_path):
    exp3, ai = inputs(tmp_path)
    model = "Keras ResNet50 ImageNet weights, output restricted to the 10 ImageWoof classes"
    for directory in (exp3, ai):
        path = directory / "metadata.json"
        meta = json.loads(path.read_text())
        meta["cloud"] = {"model": model}
        if directory == ai:
            meta["cloud"]["class_names"] = [name for _, _, name in compare_results.IMAGEWOOF_CLASSES]
            meta["cloud"]["imagenet_indices"] = [index for index, _, _ in compare_results.IMAGEWOOF_CLASSES]
        path.write_text(json.dumps(meta))
    compare_results.compare(exp3, ai, tmp_path / "output")
    meta["cloud"]["imagenet_indices"][0] += 1
    (ai / "metadata.json").write_text(json.dumps(meta))
    with pytest.raises(ValueError, match="cloud model identity"):
        compare_results.compare(exp3, ai, tmp_path / "other-output")


def test_conflicting_labels_and_duplicate_images_fail(tmp_path):
    exp3, ai = inputs(tmp_path)
    path = ai / "results" / "jpegai_bpp8.json"
    records = json.loads(path.read_text())
    records[0]["true_label"] = "cat"
    path.write_text(json.dumps(records))
    with pytest.raises(ValueError, match="Conflicting ground-truth"):
        compare_results.compare(exp3, ai, tmp_path / "output")
    records[0]["image"] = records[1]["image"]
    path.write_text(json.dumps(records))
    with pytest.raises(ValueError, match="duplicate image"):
        compare_results.compare(exp3, ai, tmp_path / "output")


def test_image_matching_accepts_windows_paths():
    assert compare_results.image_key(r"C:\data\val\breed\a.jpg", r"C:\data\val") == "breed/a.jpg"
    with pytest.raises(ValueError, match="not under dataset"):
        compare_results.image_key(r"C:\data\val2\breed\a.jpg", r"C:\data\val")
