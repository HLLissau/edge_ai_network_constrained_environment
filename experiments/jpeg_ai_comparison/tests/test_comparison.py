import json
import sys
from pathlib import Path
from unittest.mock import patch

import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
import pytest
from PIL import Image

EXPERIMENT = Path(__file__).resolve().parents[1]
ROOT = EXPERIMENT.parents[1]
sys.path.insert(0, str(EXPERIMENT))
sys.path.insert(0, str(ROOT / "experiments/compression_experiment_3"))
sys.path.insert(0, str(ROOT / "laptop"))
import jpeg_ai_codec  # noqa: E402
import lora_toa  # noqa: E402
import plot_jpeg_ai  # noqa: E402
import run_comparison  # noqa: E402
import run_experiment as exp3  # noqa: E402
from image_metrics import psnr, ssim  # noqa: E402


def random_rgb(height, width, seed=0):
    return np.random.default_rng(seed).integers(0, 256, (height, width, 3), dtype=np.uint8)


def test_airtime_matches_firmware_profile():
    assert lora_toa.packet_airtime_us(7, 255) == 99_904
    assert lora_toa.packet_airtime_us(12, 255) == 1_927_168
    assert lora_toa.fragment_count(100_352) == 412
    assert lora_toa.image_airtime_s(244, 7) == lora_toa.packet_airtime_us(7, 255) / 1e6
    # A partial last fragment is shorter than a full one.
    assert lora_toa.image_airtime_s(245, 7) == pytest.approx((lora_toa.packet_airtime_us(7, 255) + lora_toa.packet_airtime_us(7, 12)) / 1e6)
    assert lora_toa.duty_cycle_transfer_s(0.09) == pytest.approx(1.0)
    assert lora_toa.result_packet_bytes("Shih-Tzu") == 11 + 1 + 8 + 2
    with pytest.raises(ValueError):
        lora_toa.packet_airtime_us(6, 10)


def test_quality_metrics_are_sane():
    image = random_rgb(64, 64)
    assert psnr(image, image) == float("inf")
    assert ssim(image, image) == pytest.approx(1.0)
    noisy = np.clip(image.astype(int) + 10, 0, 255).astype(np.uint8)
    assert psnr(image, noisy) == pytest.approx(10 * np.log10(255 ** 2 / np.mean((image.astype(float) - noisy.astype(float)) ** 2)))
    assert ssim(image, noisy) < 1.0


def test_target_bpp_and_timing_parser():
    assert jpeg_ai_codec.target_bpp_x100(6_272) == 100  # 224*224 pixels at 1 bit/pixel = 6272 bytes
    assert jpeg_ai_codec.target_bpp_x100(1) == 1
    assert jpeg_ai_codec.parse_total("0:00:02.034575") == pytest.approx(2.034575)
    assert jpeg_ai_codec.parse_total("1:02:03.5") == pytest.approx(3723.5)
    # Printed by the reference software when the wall clock stepped back during a 0.1 s measurement.
    assert jpeg_ai_codec.parse_total("-1 day, 23:59:59.997648") == pytest.approx(-0.002352)
    assert jpeg_ai_codec.parse_total("1 day, 0:00:01") == pytest.approx(86401)
    assert np.isnan(jpeg_ai_codec.valid_seconds(-0.002352)) and jpeg_ai_codec.valid_seconds(0.1) == 0.1
    assert run_comparison.mean_timing([1.0, float("nan"), 3.0]) == 2.0
    assert np.isnan(run_comparison.mean_timing([float("nan")]))
    with pytest.raises(jpeg_ai_codec.JpegAiError):
        jpeg_ai_codec.parse_total("n/a")
    assert run_comparison.bpp_to_target(0.04) == 4 and run_comparison.bpp_to_target(0.0001) == 1


def fake_samples(per_class):
    return [
        (Path(f"{synset}/img{index:02d}.jpg"), breed)
        for _, synset, breed in exp3.IMAGEWOOF_CLASSES for index in range(per_class)
    ]


def test_select_subset_is_stratified_and_deterministic():
    samples = fake_samples(5)
    subset = run_comparison.select_subset(samples, 23)
    assert len(subset) == 23
    counts = pd.Series([label for _, label in subset]).value_counts()
    assert sorted(counts.tolist()) == [2] * 7 + [3] * 3
    assert set(counts.index[counts == 3]) == set(exp3.BREEDS[:3])
    assert all(path.name in {"img00.jpg", "img01.jpg", "img02.jpg"} for path, _ in subset)
    assert run_comparison.select_subset(samples, None) == samples
    with pytest.raises(ValueError, match="requested"):
        run_comparison.select_subset(samples, 60)


def test_build_jobs_match_each_image_to_its_jpge_size():
    jobs = run_comparison.build_jobs(["a", "b"], {50: [6_272, 3_136], 10: [1_000, 2_000]}, [4, 8])
    by_name = {job.name: job for job in jobs}
    assert len(jobs) == len(by_name) == 8
    assert by_name["q50/a"].target_bpp_x100 == 100 and by_name["q50/b"].target_bpp_x100 == 50
    assert by_name["q10/b"] == jpeg_ai_codec.Job("q10/b", "b", jpeg_ai_codec.target_bpp_x100(2_000))
    assert by_name["bpp8/a"].target_bpp_x100 == 8


def test_paired_counts_and_airtime_columns():
    def record(label, prediction, size=100):
        return {"true_label": label, "prediction": prediction, "size_bytes": size}

    ai = [record("a", "a"), record("a", "a"), record("a", "b"), record("a", "a")]
    jpeg = [record("a", "a"), record("a", "b"), record("a", "b"), record("a", "b")]
    only_ai, only_jpeg, p_value = run_comparison.paired_counts(ai, jpeg)
    assert (only_ai, only_jpeg) == (2, 0) and p_value == pytest.approx(0.5)
    image = run_comparison.airtime_metrics([record("a", "a", 244)], result_only=False)
    result = run_comparison.airtime_metrics([record("a", "a", 15)], result_only=True)
    assert image["MeanAirtimeSF7_s"] == pytest.approx(lora_toa.packet_airtime_us(7, 255) / 1e6)
    assert result["MeanAirtimeSF12_s"] == pytest.approx(lora_toa.packet_airtime_us(12, 15) / 1e6)
    assert image["MeanDutyCycleSF7_s"] == pytest.approx(image["MeanAirtimeSF7_s"] / 0.09)


class ContainerDouble:
    """Stands in for `docker run ... run_jobs.sh`: writes the files the real container would produce."""

    def __init__(self, work_dir):
        self.work_dir = work_dir
        self.calls = 0

    def __call__(self, command, **kwargs):
        self.calls += 1
        manifest = Path(command[command.index("/work/manifest.txt")].replace("/work", str(self.work_dir)))
        for line in manifest.read_text().splitlines():
            name, source, target = line.split()
            out = self.work_dir / "out" / name
            out.parent.mkdir(parents=True, exist_ok=True)
            out.with_name(out.name + ".bits").write_bytes(b"x" * int(target))
            Image.open(self.work_dir / "in" / f"{source}.png").save(out.with_name(out.name + ".rec.png"))
            decode_total = "-1 day, 23:59:59.997648" if name.startswith("glitch/") else "0:00:00.3"
            out.with_name(out.name + ".json").write_text(json.dumps({"encode_total": "0:00:02.5", "decode_total": decode_total}))
        return type("Completed", (), {"stdout": "", "returncode": 0})()


def test_codec_wrapper_runs_jobs_once_and_reuses_results(tmp_path):
    codec = jpeg_ai_codec.JpegAiCodec(tmp_path, tmp_path / "repo", parallel=2)
    double = ContainerDouble(codec.work_dir)
    sources = {"a": random_rgb(224, 224, 1), "b": random_rgb(224, 224, 2)}
    jobs = [jpeg_ai_codec.Job("q50/a", "a", 30), jpeg_ai_codec.Job("bpp8/b", "b", 8), jpeg_ai_codec.Job("glitch/a", "a", 5)]
    with patch.object(jpeg_ai_codec.JpegAiCodec, "prepare"), patch.object(jpeg_ai_codec.subprocess, "run", double):
        results = codec.run(sources, jobs)
        assert double.calls == 1
        assert results["q50/a"].bits_bytes == 30 and results["bpp8/b"].bits_bytes == 8
        assert results["q50/a"].encode_s == 2.5 and results["q50/a"].decode_s == pytest.approx(0.3)
        # A negative timer reading is a clock glitch: the job still succeeds, its decode time is missing.
        assert results["glitch/a"].encode_s == 2.5 and np.isnan(results["glitch/a"].decode_s)
        np.testing.assert_array_equal(results["bpp8/b"].reconstruction, sources["b"])
        codec.run(sources, jobs)
        assert double.calls == 1  # finished jobs are not rerun
        with pytest.raises(KeyError):
            codec.run(sources, [jpeg_ai_codec.Job("x", "missing", 4)])


def test_codec_wrapper_reports_failed_container(tmp_path):
    codec = jpeg_ai_codec.JpegAiCodec(tmp_path, tmp_path / "repo")
    failed = type("Completed", (), {"stdout": "FAILED encode q50/a\n", "returncode": 1})()
    with patch.object(jpeg_ai_codec.JpegAiCodec, "prepare"), patch.object(jpeg_ai_codec.subprocess, "run", return_value=failed):
        with pytest.raises(jpeg_ai_codec.JpegAiError, match="FAILED encode"):
            codec.run({"a": random_rgb(224, 224)}, [jpeg_ai_codec.Job("q50/a", "a", 30)])


def test_prepare_requires_models(tmp_path):
    with pytest.raises(jpeg_ai_codec.JpegAiError, match="model files"):
        jpeg_ai_codec.JpegAiCodec(tmp_path / "work", tmp_path / "repo").prepare()


class FakeCodec:
    """Replaces the Docker codec: reconstruction is the source plus a constant shift, size follows the target."""

    def __init__(self, work_dir, repo, image, parallel):
        self.docker = "docker"

    def run(self, sources, jobs):
        return {
            job.name: jpeg_ai_codec.CodecResult(
                job.name, max(1, job.target_bpp_x100 * 224 * 224 // 800),
                np.clip(sources[job.source].astype(int) + 3, 0, 255).astype(np.uint8), 2.0, 0.3,
            )
            for job in jobs
        }


def test_end_to_end(tmp_path):
    dataset = tmp_path / "input"
    for index, (_, synset, _) in enumerate(exp3.IMAGEWOOF_CLASSES):
        folder = dataset / synset
        folder.mkdir(parents=True)
        for variant in range(2):
            Image.fromarray(random_rgb(240, 320, index * 2 + variant)).save(folder / f"{synset}_{variant}.JPEG")
    output = tmp_path / "output"
    arguments = ["--input", str(dataset), "--output", str(output), "--num-images", "10", "--qualities", "50", "10",
                 "--jpeg-ai-bpp", "0.08", "--threads", "2"]
    with patch.object(run_comparison, "JpegAiCodec", FakeCodec), \
            patch.object(run_comparison, "git_commit", return_value="abc"), \
            patch.object(run_comparison, "docker_image_id", return_value="sha256:x"):
        run_comparison.main(arguments)
    metrics = pd.read_csv(output / "metrics.csv")
    assert metrics["Variant"].tolist() == [
        "edge_raw", "cloud_raw", "cloud_q50", "cloud_q10", "jpegai_q50", "jpegai_q10", "jpegai_bpp8",
    ]
    assert (metrics["Images"] == 10).all()
    edge, raw, jpeg, ai = metrics.iloc[0], metrics.iloc[1], metrics.iloc[2], metrics.iloc[4]
    assert edge["Arm"] == "1_edge_raw" and edge["Backend"] == "desktop_emulation"
    assert 14 <= edge["MeanBytes"] <= 40  # one result packet carrying a breed label
    assert edge["MeanAirtimeSF7_s"] < raw["MeanAirtimeSF7_s"] / 100
    assert raw["MeanBytes"] == 224 * 224 * 2
    assert jpeg["Arm"] == "2_cloud_jpeg" and jpeg["MeanPSNR"] > 0 and 0 < jpeg["MeanSSIM"] <= 1
    assert ai["Arm"] == "3_cloud_jpeg_ai" and ai["MatchedJpgeVariant"] == "cloud_q50" and ai["MeanEncodeS"] == 2.0
    assert ai["PairedOnlyJpegAiCorrect"] + ai["PairedOnlyJpegCorrect"] <= 10
    assert 0 <= ai["PairedMcNemarPValue"] <= 1 and ai["MeanSizeRatioToJpge"] > 0
    assert metrics.iloc[6]["Setting"] == "fixed 0.08 bpp" and metrics.iloc[6]["MeanBytes"] == 8 * 224 * 224 // 800
    records = json.loads((output / "results/jpegai_q50.json").read_text())
    assert len(records) == 10 and {"psnr", "ssim", "matched_jpge_bytes", "encode_s"} <= set(records[0])
    metadata = json.loads((output / "metadata.json").read_text())
    assert metadata["images"] == 10 and metadata["jpeg_ai"]["commit"] == "abc"
    assert metadata["lora"]["duty_cycle"] == 0.09 and metadata["caveats"]
    for name in ("accuracy_vs_bytes.png", "accuracy_vs_airtime.png", "fidelity_vs_bytes.png"):
        with Image.open(output / name) as image:
            assert image.width > 100


def test_plots_work_without_jpeg_ai(tmp_path):
    rows = [
        {"Variant": "edge_raw", "Arm": "1_edge_raw", "Model": "edge", "Backend": "device", "Images": 10, "Accuracy": 0.9,
         "AccuracyCI95Low": 0.6, "AccuracyCI95High": 0.98, "MeanBytes": 16, "MeanAirtimeSF7_s": 0.05, "MeanAirtimeSF12_s": 0.8},
        {"Variant": "cloud_raw", "Arm": "ref_cloud_raw", "Model": "cloud", "Images": 10, "Accuracy": 0.95,
         "AccuracyCI95Low": 0.7, "AccuracyCI95High": 0.99, "MeanBytes": 100352, "MeanAirtimeSF7_s": 41.1, "MeanAirtimeSF12_s": 792.0},
        {"Variant": "cloud_q50", "Arm": "2_cloud_jpeg", "Model": "cloud", "Images": 10, "Accuracy": 0.9,
         "AccuracyCI95Low": 0.6, "AccuracyCI95High": 0.98, "MeanBytes": 6700, "MeanAirtimeSF7_s": 2.8, "MeanAirtimeSF12_s": 53.0,
         "MeanPSNR": 30.0, "MeanSSIM": 0.9},
    ]
    pd.DataFrame(rows).to_csv(tmp_path / "metrics.csv", index=False)
    paths = plot_jpeg_ai.plot_comparison(tmp_path)
    assert [path.name for path in paths] == ["accuracy_vs_bytes.png", "accuracy_vs_airtime.png", "fidelity_vs_bytes.png"]
    assert all(path.is_file() for path in paths)
