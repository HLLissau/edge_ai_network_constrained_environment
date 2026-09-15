from __future__ import annotations

import json
import os
import random
import re
from pathlib import Path

import numpy as np
import tensorflow as tf
from sklearn.metrics import confusion_matrix
from sklearn.model_selection import train_test_split
from sklearn.utils.class_weight import compute_class_weight

from export_model import export_quantized_model, export_reserved_holdout
from utils import ensure_dir, plot_confusion_matrix, write_json


os.environ["TF_CPP_MIN_LOG_LEVEL"] = "2"
tf.get_logger().setLevel("ERROR")

RANDOM_SEED = 42
INPUT_WIDTH = int(os.environ.get("IMAGEWOOF_INPUT_WIDTH", "320"))
INPUT_HEIGHT = int(os.environ.get("IMAGEWOOF_INPUT_HEIGHT", "240"))
BATCH_SIZE = int(os.environ.get("IMAGEWOOF_BATCH_SIZE", "32"))
EPOCHS = int(os.environ.get("IMAGEWOOF_EPOCHS", "30"))
VALIDATION_SPLIT = float(os.environ.get("IMAGEWOOF_VALIDATION_SPLIT", "0.1"))
PREFETCH_BUFFER = int(os.environ.get("IMAGEWOOF_PREFETCH_BUFFER", "1"))
PARALLEL_CALLS = int(os.environ.get("IMAGEWOOF_PARALLEL_CALLS", "2"))
AUGMENTATION_PAD = 8
INITIAL_LEARNING_RATE = float(os.environ.get("IMAGEWOOF_INITIAL_LR", "0.0008"))
WEIGHT_DECAY = float(os.environ.get("IMAGEWOOF_WEIGHT_DECAY", "1e-5"))
LABEL_SMOOTHING = float(os.environ.get("IMAGEWOOF_LABEL_SMOOTHING", "0.05"))
CLASS_WEIGHT_MODE = os.environ.get("IMAGEWOOF_CLASS_WEIGHT", "auto").strip().lower()

DATASET_ROOT = Path(os.environ.get("IMAGEWOOF_DATASET_ROOT", "../data/imagewoof2-320"))
TRAIN_ROOT = DATASET_ROOT / "train"
RESERVED_ROOT = DATASET_ROOT / "val"

GEN_DIR = ensure_dir("gen")
FIRMWARE_DIR = Path("../firmware/edge/components/inference")
OUTPUT_EDGE_DIR = GEN_DIR / "reserved_edge"

# Standard fast.ai ImageWoof synset -> breed name mapping.
IMAGEWOOF_SYNSET_NAMES = {
    "n02086240": "Shih-Tzu",
    "n02087394": "Rhodesian Ridgeback",
    "n02088364": "Beagle",
    "n02089973": "English Foxhound",
    "n02093754": "Border Terrier",
    "n02096294": "Australian Terrier",
    "n02099601": "Golden Retriever",
    "n02105641": "Old English Sheepdog",
    "n02111889": "Samoyed",
    "n02115641": "Dingo",
}


def canonical_class_name(folder_name: str) -> str:
    # ImageWoof directories are bare WordNet synset IDs (e.g. "n02086240") with no
    # descriptive suffix, so stripping the synset prefix alone would leave an empty
    # string. Map known ImageWoof synsets to their breed names explicitly.
    if folder_name in IMAGEWOOF_SYNSET_NAMES:
        return IMAGEWOOF_SYNSET_NAMES[folder_name]

    stripped = re.sub(r"^n\d+[-_]*", "", folder_name)
    stripped = stripped.replace("_", " ").replace("-", " ").strip()
    if not stripped:
        raise ValueError(
            f"Cannot derive a class name for folder '{folder_name}'. Add it to IMAGEWOOF_SYNSET_NAMES."
        )
    return " ".join(word.capitalize() for word in stripped.split())


def discover_class_folders(root: Path) -> list[Path]:
    if not root.exists():
        raise FileNotFoundError(
            f"Dataset root not found: {root}. Download and extract imagewoof2-320.tgz (preferred) or imagewoof2-160.tgz first."
        )
    class_dirs = [entry for entry in root.iterdir() if entry.is_dir()]
    class_dirs.sort(key=lambda entry: entry.name)
    return class_dirs


def collect_samples(root: Path, class_dirs: list[Path]) -> tuple[list[str], list[int]]:
    image_paths: list[str] = []
    labels: list[int] = []
    for label_index, class_dir in enumerate(class_dirs):
        for image_path in sorted(class_dir.glob("*")):
            if image_path.suffix.lower() in {".jpg", ".jpeg", ".png"}:
                image_paths.append(str(image_path))
                labels.append(label_index)
    return image_paths, labels


def augment_image(image: tf.Tensor, label: tf.Tensor) -> tuple[tf.Tensor, tf.Tensor]:
    image = tf.pad(image, [[AUGMENTATION_PAD, AUGMENTATION_PAD], [AUGMENTATION_PAD, AUGMENTATION_PAD], [0, 0]], mode="REFLECT")
    image = tf.image.random_crop(image, [INPUT_HEIGHT, INPUT_WIDTH, 3])
    image = tf.image.random_flip_left_right(image)
    image = tf.image.random_contrast(image, 0.85, 1.15)
    image = tf.image.random_brightness(image, 0.08)
    image = tf.image.random_saturation(image, 0.9, 1.1)
    return image, label


def decode_image(path: tf.Tensor, label: tf.Tensor) -> tuple[tf.Tensor, tf.Tensor]:
    raw = tf.io.read_file(path)
    image = tf.image.decode_jpeg(raw, channels=3)
    image = tf.image.resize(image, [INPUT_HEIGHT, INPUT_WIDTH], method="bilinear")
    image = tf.cast(image, tf.float32) / 255.0
    image = tf.clip_by_value(image, 0.0, 1.0)
    return image, label


def build_dataset(image_paths: list[str], labels: list[int], training: bool) -> tf.data.Dataset:
    dataset = tf.data.Dataset.from_tensor_slices((image_paths, labels))
    if training:
        # Shuffle file paths (small strings) before decode to avoid buffering full image tensors.
        dataset = dataset.shuffle(
            buffer_size=max(256, len(image_paths)),
            seed=RANDOM_SEED,
            reshuffle_each_iteration=True,
        )
    parallel_calls = tf.data.AUTOTUNE if PARALLEL_CALLS <= 0 else PARALLEL_CALLS
    dataset = dataset.map(decode_image, num_parallel_calls=parallel_calls)
    if training:
        dataset = dataset.map(augment_image, num_parallel_calls=parallel_calls)
    dataset = dataset.batch(BATCH_SIZE)
    if PREFETCH_BUFFER <= 0:
        dataset = dataset.prefetch(tf.data.AUTOTUNE)
    else:
        dataset = dataset.prefetch(PREFETCH_BUFFER)
    return dataset


def make_model(num_classes: int) -> tf.keras.Model:
    inputs = tf.keras.Input(shape=(INPUT_HEIGHT, INPUT_WIDTH, 3), name="image")
    x = tf.keras.layers.Conv2D(16, 3, padding="same", activation="relu")(inputs)
    x = tf.keras.layers.BatchNormalization()(x)
    x = tf.keras.layers.MaxPooling2D()(x)
    x = tf.keras.layers.SeparableConv2D(32, 3, padding="same", activation="relu")(x)
    x = tf.keras.layers.BatchNormalization()(x)
    x = tf.keras.layers.MaxPooling2D()(x)
    x = tf.keras.layers.SeparableConv2D(64, 3, padding="same", activation="relu")(x)
    x = tf.keras.layers.BatchNormalization()(x)
    x = tf.keras.layers.SeparableConv2D(64, 3, padding="same", activation="relu")(x)
    x = tf.keras.layers.BatchNormalization()(x)
    x = tf.keras.layers.SeparableConv2D(64, 3, padding="same", activation="relu")(x)
    x = tf.keras.layers.BatchNormalization()(x)
    x = tf.keras.layers.GlobalAveragePooling2D()(x)
    x = tf.keras.layers.Dropout(0.3)(x)
    x = tf.keras.layers.Dense(96, activation="relu")(x)
    outputs = tf.keras.layers.Dense(num_classes, activation="softmax")(x)

    model = tf.keras.Model(inputs=inputs, outputs=outputs, name="imagewoof_cnn")
    if WEIGHT_DECAY > 0.0:
        optimizer = tf.keras.optimizers.AdamW(learning_rate=INITIAL_LEARNING_RATE, weight_decay=WEIGHT_DECAY)
    else:
        optimizer = tf.keras.optimizers.Adam(learning_rate=INITIAL_LEARNING_RATE)
    try:
        loss = tf.keras.losses.SparseCategoricalCrossentropy(label_smoothing=LABEL_SMOOTHING)
    except TypeError:
        loss = tf.keras.losses.SparseCategoricalCrossentropy()
    model.compile(
        optimizer=optimizer,
        loss=loss,
        metrics=["accuracy"],
    )
    return model


def compute_class_weights(labels: list[int]) -> dict[int, float]:
    classes = np.unique(labels)
    weights = compute_class_weight(class_weight="balanced", classes=classes, y=np.array(labels))
    return {int(class_index): float(weight) for class_index, weight in zip(classes, weights)}


def resolve_class_weight(labels: list[int]) -> dict[int, float] | None:
    if CLASS_WEIGHT_MODE in {"off", "false", "0", "no"}:
        return None
    if CLASS_WEIGHT_MODE in {"on", "true", "1", "yes"}:
        return compute_class_weights(labels)

    counts = np.bincount(np.array(labels, dtype=np.int32))
    non_zero_counts = counts[counts > 0]
    if non_zero_counts.size == 0:
        return None
    imbalance_ratio = float(non_zero_counts.max() / non_zero_counts.min())
    if imbalance_ratio >= 1.25:
        return compute_class_weights(labels)
    return None


def main() -> None:
    random.seed(RANDOM_SEED)
    np.random.seed(RANDOM_SEED)
    tf.random.set_seed(RANDOM_SEED)

    train_class_dirs = discover_class_folders(TRAIN_ROOT)
    reserved_class_dirs = discover_class_folders(RESERVED_ROOT)

    train_class_names = [canonical_class_name(directory.name) for directory in train_class_dirs]
    reserved_class_names = [canonical_class_name(directory.name) for directory in reserved_class_dirs]

    if train_class_names != reserved_class_names:
        raise RuntimeError(
            "Class order mismatch between train and val splits. The extracted ImageWoof dataset must contain the same classes in both splits."
        )

    class_names = train_class_names
    train_paths, train_labels = collect_samples(TRAIN_ROOT, train_class_dirs)
    reserved_paths, reserved_labels = collect_samples(RESERVED_ROOT, reserved_class_dirs)

    train_paths, val_paths, train_labels, val_labels = train_test_split(
        train_paths,
        train_labels,
        test_size=VALIDATION_SPLIT,
        random_state=RANDOM_SEED,
        stratify=train_labels,
    )

    train_dataset = build_dataset(train_paths, train_labels, training=True)
    val_dataset = build_dataset(val_paths, val_labels, training=False)
    reserved_dataset = build_dataset(reserved_paths, reserved_labels, training=False)

    class_weight = resolve_class_weight(train_labels)

    model = make_model(len(class_names))
    model.summary()

    callbacks = [
        tf.keras.callbacks.EarlyStopping(monitor="val_loss", patience=10, restore_best_weights=True, min_delta=1e-3),
        tf.keras.callbacks.ReduceLROnPlateau(monitor="val_loss", factor=0.5, patience=4, min_lr=1e-5),
    ]

    history = model.fit(
        train_dataset,
        validation_data=val_dataset,
        epochs=EPOCHS,
        shuffle=False,
        class_weight=class_weight,
        callbacks=callbacks,
        verbose=1,
    )

    reserved_loss, reserved_accuracy = model.evaluate(reserved_dataset, verbose=1)
    print(f"Reserved holdout accuracy: {reserved_accuracy:.4f}")

    y_true = np.array(reserved_labels)
    y_pred_prob = model.predict(reserved_dataset, verbose=0)
    y_pred = np.argmax(y_pred_prob, axis=1)
    cm = confusion_matrix(y_true, y_pred)
    plot_confusion_matrix(cm, class_names, title="ImageWoof_Confusion_Matrix")

    export_quantized_model(
        model=model,
        representative_paths=train_paths,
        input_width=INPUT_WIDTH,
        input_height=INPUT_HEIGHT,
        class_names=class_names,
        output_dir=GEN_DIR,
        firmware_dir=FIRMWARE_DIR,
    )

    export_reserved_holdout(
        image_paths=reserved_paths,
        labels=reserved_labels,
        class_names=class_names,
        output_dir=OUTPUT_EDGE_DIR,
        model_width=INPUT_WIDTH,
        model_height=INPUT_HEIGHT,
        upload_width=INPUT_WIDTH,
        upload_height=INPUT_HEIGHT,
    )

    write_json(
        GEN_DIR / "training_metadata.json",
        {
            "dataset_root": str(DATASET_ROOT),
            "input_width": INPUT_WIDTH,
            "input_height": INPUT_HEIGHT,
            "batch_size": BATCH_SIZE,
            "prefetch_buffer": PREFETCH_BUFFER,
            "epochs": EPOCHS,
            "class_names": class_names,
            "history": history.history,
            "reserved_accuracy": float(reserved_accuracy),
            "reserved_loss": float(reserved_loss),
        },
    )

    print("DONE")


if __name__ == "__main__":
    main()
