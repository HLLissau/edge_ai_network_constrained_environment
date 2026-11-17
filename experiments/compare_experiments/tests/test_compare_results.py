import csv
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import compare_results  # noqa: E402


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
    assert (output / "accuracy_vs_bytes.png").is_file()
    assert (output / "accuracy_vs_quality.png").is_file()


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
