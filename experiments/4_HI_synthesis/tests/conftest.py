import json

import pytest


@pytest.fixture(scope="session")
def hi_source(tmp_path_factory):
    source = tmp_path_factory.mktemp("device-results")
    results = source / "results"
    results.mkdir()
    edge = []
    cloud = []
    for index in range(200):
        label = f"class_{index % 10}"
        confidence = 0.55 + (index % 40) / 100
        edge.append({
            "image": f"image_{index}", "true_label": label,
            "prediction": label if index % 3 else "other",
            "probabilities": {label: confidence if index % 3 else 1 - confidence,
                              "other": 1 - confidence if index % 3 else confidence},
        })
        cloud.append({
            "image": f"image_{index}", "true_label": label,
            "prediction": label if index % 5 else "other", "size_bytes": 1000,
        })
    (results / "edge_raw.json").write_text(json.dumps(edge), encoding="utf-8")
    (results / "cloud_raw.json").write_text(json.dumps(cloud), encoding="utf-8")
    for quality in (100, 95, 90, 80, 70, 60, 50, 40, 30, 20, 15):
        (results / f"cloud_q{quality}.json").write_text(json.dumps(cloud), encoding="utf-8")
    (source / "metrics.csv").write_text(
        "Variant,Accuracy\nedge_raw,0.665\ncloud_raw,0.8\n", encoding="utf-8"
    )
    return source
