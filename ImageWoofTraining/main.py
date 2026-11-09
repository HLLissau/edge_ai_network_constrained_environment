from __future__ import annotations

import os
import random
import re
from copy import deepcopy
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from sklearn.metrics import confusion_matrix
from sklearn.model_selection import train_test_split
from sklearn.utils.class_weight import compute_class_weight
from torch.utils.data import DataLoader

from dataset import ImageWoofDataset
from distillation import distillation_loss, load_teacher_targets
from export_model import export_reserved_holdout, save_export_artifacts
from model_arch import CUSTOM_ARCH, build_model
from utils import ensure_dir, plot_confusion_matrix, write_json

RANDOM_SEED = 42
# "custom" is the from-scratch ImageWoofCNN; any other value is a timm model name
# (e.g. "mobilenetv2_050.lamb_in1k") fine-tuned from ImageNet weights.
ARCH = os.environ.get("IMAGEWOOF_ARCH", CUSTOM_ARCH).strip()
INPUT_WIDTH = int(os.environ.get("IMAGEWOOF_INPUT_WIDTH", "224"))
INPUT_HEIGHT = int(os.environ.get("IMAGEWOOF_INPUT_HEIGHT", "224"))
UPLOAD_WIDTH = 320
UPLOAD_HEIGHT = 240
BATCH_SIZE = int(os.environ.get("IMAGEWOOF_BATCH_SIZE", "32"))
EPOCHS = int(os.environ.get("IMAGEWOOF_EPOCHS", "120"))
VALIDATION_SPLIT = float(os.environ.get("IMAGEWOOF_VALIDATION_SPLIT", "0.1"))
NUM_WORKERS = int(os.environ.get("IMAGEWOOF_PARALLEL_CALLS", "2"))
AUGMENTATION_PAD = 8
INITIAL_LEARNING_RATE = float(os.environ.get("IMAGEWOOF_INITIAL_LR", "0.0008"))
WEIGHT_DECAY = float(os.environ.get("IMAGEWOOF_WEIGHT_DECAY", "1e-5"))
LABEL_SMOOTHING = float(os.environ.get("IMAGEWOOF_LABEL_SMOOTHING", "0.02"))
CLASS_WEIGHT_MODE = os.environ.get("IMAGEWOOF_CLASS_WEIGHT", "off").strip().lower()
DISTILLATION_WEIGHT = float(os.environ.get("IMAGEWOOF_DISTILLATION_WEIGHT", "0.2"))
DISTILLATION_TEMPERATURE = float(os.environ.get("IMAGEWOOF_DISTILLATION_TEMPERATURE", "4.0"))
TEACHER_TARGET_BATCH_SIZE = int(os.environ.get("IMAGEWOOF_TEACHER_BATCH_SIZE", "32"))
RGB565_INPUT = os.environ.get("IMAGEWOOF_RGB565", "true").strip().lower() not in {
    "0", "false", "no", "off"
}
EVALUATE_RESERVED = os.environ.get("IMAGEWOOF_EVALUATE_RESERVED", "true").strip().lower() not in {
    "0", "false", "no", "off"
}
EARLY_STOPPING_ENABLED = os.environ.get("IMAGEWOOF_EARLY_STOPPING", "true").strip().lower() not in {
    "0", "false", "no", "off"
}
EARLY_STOPPING_PATIENCE = 10
EARLY_STOPPING_MIN_DELTA = 1e-3
MIN_LEARNING_RATE = 1e-5

DATASET_ROOT = Path(os.environ.get("IMAGEWOOF_DATASET_ROOT", "../data/imagewoof2-320"))
TRAIN_ROOT = DATASET_ROOT / "train"
RESERVED_ROOT = DATASET_ROOT / "val"

GEN_DIR = ensure_dir(os.environ.get("IMAGEWOOF_OUTPUT_DIR", "gen"))
TEACHER_TARGET_CACHE = Path(os.environ.get("IMAGEWOOF_TEACHER_CACHE", "gen/teacher_targets.npz"))
FIRMWARE_DIR = Path(
    os.environ.get("IMAGEWOOF_FIRMWARE_DIR", "../firmware/edge/components/inference")
)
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
IMAGEWOOF_TEACHER_INDICES = {
    "Shih-Tzu": 155,
    "Rhodesian Ridgeback": 159,
    "Beagle": 162,
    "English Foxhound": 167,
    "Border Terrier": 182,
    "Australian Terrier": 193,
    "Golden Retriever": 207,
    "Old English Sheepdog": 229,
    "Samoyed": 258,
    "Dingo": 273,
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


def compute_class_weights(labels: list[int]) -> np.ndarray:
    classes = np.unique(labels)
    weights = compute_class_weight(class_weight="balanced", classes=classes, y=np.array(labels))
    full_weights = np.ones(int(np.max(classes)) + 1, dtype=np.float32)
    for class_index, weight in zip(classes, weights):
        full_weights[int(class_index)] = float(weight)
    return full_weights


def resolve_class_weight(labels: list[int]) -> np.ndarray | None:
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


def run_epoch(
    model,
    loader,
    device,
    criterion,
    optimizer=None,
    distillation_weight: float = 0.0,
    temperature: float = 4.0,
) -> tuple[float, float]:
    training = optimizer is not None
    model.train(training)
    total_loss, correct, total = 0.0, 0, 0
    for batch in loader:
        if len(batch) == 3:
            images, labels, teacher_probabilities = batch
        else:
            images, labels = batch
            teacher_probabilities = None
        images, labels = images.to(device, non_blocking=True), labels.to(device, non_blocking=True)
        with torch.set_grad_enabled(training):
            outputs = model(images)
            loss = criterion(outputs, labels)
            if training and teacher_probabilities is not None:
                teacher_probabilities = teacher_probabilities.to(device, non_blocking=True)
                teacher_loss = distillation_loss(outputs, teacher_probabilities, temperature)
                loss = (1.0 - distillation_weight) * loss + distillation_weight * teacher_loss
            if training:
                optimizer.zero_grad()
                loss.backward()
                optimizer.step()
        total_loss += loss.item() * images.size(0)
        correct += (outputs.argmax(dim=1) == labels).sum().item()
        total += images.size(0)
    return total_loss / total, correct / total


@torch.no_grad()
def predict_all(model, loader, device) -> tuple[np.ndarray, np.ndarray]:
    model.eval()
    all_preds, all_labels = [], []
    for images, labels in loader:
        outputs = model(images.to(device))
        all_preds.append(outputs.argmax(dim=1).cpu().numpy())
        all_labels.append(labels.numpy())
    return np.concatenate(all_preds), np.concatenate(all_labels)


def main() -> None:
    random.seed(RANDOM_SEED)
    np.random.seed(RANDOM_SEED)
    torch.manual_seed(RANDOM_SEED)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Using device: {device}" + (f" ({torch.cuda.get_device_name(0)})" if device.type == "cuda" else ""))

    train_class_dirs = discover_class_folders(TRAIN_ROOT)
    train_class_names = [canonical_class_name(directory.name) for directory in train_class_dirs]
    if EVALUATE_RESERVED:
        reserved_class_dirs = discover_class_folders(RESERVED_ROOT)
        reserved_class_names = [canonical_class_name(directory.name) for directory in reserved_class_dirs]
        if train_class_names != reserved_class_names:
            raise RuntimeError(
                "Class order mismatch between train and val splits. The extracted ImageWoof dataset must contain the same classes in both splits."
            )

    class_names = train_class_names
    train_paths, train_labels = collect_samples(TRAIN_ROOT, train_class_dirs)
    reserved_paths, reserved_labels = (
        collect_samples(RESERVED_ROOT, reserved_class_dirs) if EVALUATE_RESERVED else ([], [])
    )

    train_paths, val_paths, train_labels, val_labels = train_test_split(
        train_paths,
        train_labels,
        test_size=VALIDATION_SPLIT,
        random_state=RANDOM_SEED,
        stratify=train_labels,
    )

    if not 0.0 <= DISTILLATION_WEIGHT <= 1.0:
        raise ValueError("IMAGEWOOF_DISTILLATION_WEIGHT must be between 0 and 1.")
    if DISTILLATION_TEMPERATURE <= 0.0:
        raise ValueError("IMAGEWOOF_DISTILLATION_TEMPERATURE must be positive.")

    teacher_targets = None
    if DISTILLATION_WEIGHT > 0.0:
        teacher_class_indices = [IMAGEWOOF_TEACHER_INDICES[name] for name in class_names]
        teacher_targets = load_teacher_targets(
            image_paths=train_paths,
            labels=train_labels,
            class_indices=teacher_class_indices,
            height=INPUT_HEIGHT,
            width=INPUT_WIDTH,
            cache_path=TEACHER_TARGET_CACHE,
            batch_size=TEACHER_TARGET_BATCH_SIZE,
            rgb565=RGB565_INPUT,
        )

    train_dataset = ImageWoofDataset(
        train_paths,
        train_labels,
        INPUT_HEIGHT,
        INPUT_WIDTH,
        training=True,
        pad=AUGMENTATION_PAD,
        teacher_targets=teacher_targets,
        rgb565=RGB565_INPUT,
    )
    val_dataset = ImageWoofDataset(
        val_paths, val_labels, INPUT_HEIGHT, INPUT_WIDTH, training=False, rgb565=RGB565_INPUT
    )
    reserved_dataset = (
        ImageWoofDataset(
            reserved_paths, reserved_labels, INPUT_HEIGHT, INPUT_WIDTH, training=False, rgb565=RGB565_INPUT
        )
        if EVALUATE_RESERVED
        else None
    )

    pin_memory = device.type == "cuda"

    def make_loader(dataset, shuffle: bool) -> DataLoader:
        return DataLoader(dataset, batch_size=BATCH_SIZE, shuffle=shuffle, num_workers=NUM_WORKERS, pin_memory=pin_memory)

    train_loader = make_loader(train_dataset, shuffle=True)
    val_loader = make_loader(val_dataset, shuffle=False)
    reserved_loader = make_loader(reserved_dataset, shuffle=False) if reserved_dataset is not None else None

    class_weight = resolve_class_weight(train_labels)
    class_weight_tensor = torch.tensor(class_weight, dtype=torch.float32).to(device) if class_weight is not None else None

    model = build_model(ARCH, len(class_names), pretrained=True).to(device)
    print(model)
    if DISTILLATION_WEIGHT > 0.0:
        print(
            f"Distilling from ImageNet ResNet-50 (weight={DISTILLATION_WEIGHT}, "
            f"temperature={DISTILLATION_TEMPERATURE})."
        )

    if WEIGHT_DECAY > 0.0:
        optimizer = torch.optim.AdamW(model.parameters(), lr=INITIAL_LEARNING_RATE, weight_decay=WEIGHT_DECAY)
    else:
        optimizer = torch.optim.Adam(model.parameters(), lr=INITIAL_LEARNING_RATE)
    criterion = nn.CrossEntropyLoss(weight=class_weight_tensor, label_smoothing=LABEL_SMOOTHING)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=EPOCHS, eta_min=MIN_LEARNING_RATE)

    history = {"loss": [], "accuracy": [], "val_loss": [], "val_accuracy": []}
    best_val_loss = float("inf")
    best_val_accuracy = float("-inf")
    best_accuracy_epoch = 0
    best_accuracy_state = deepcopy(model.state_dict())
    patience_counter = 0

    for epoch in range(EPOCHS):
        train_loss, train_acc = run_epoch(
            model,
            train_loader,
            device,
            criterion,
            optimizer,
            distillation_weight=DISTILLATION_WEIGHT,
            temperature=DISTILLATION_TEMPERATURE,
        )
        val_loss, val_acc = run_epoch(model, val_loader, device, criterion, optimizer=None)
        scheduler.step()

        history["loss"].append(train_loss)
        history["accuracy"].append(train_acc)
        history["val_loss"].append(val_loss)
        history["val_accuracy"].append(val_acc)
        print(
            f"Epoch {epoch + 1}/{EPOCHS} - loss: {train_loss:.4f} - accuracy: {train_acc:.4f} "
            f"- val_loss: {val_loss:.4f} - val_accuracy: {val_acc:.4f}"
        )

        if val_acc > best_val_accuracy:
            best_val_accuracy = val_acc
            best_accuracy_epoch = epoch + 1
            best_accuracy_state = deepcopy(model.state_dict())

        if val_loss < best_val_loss - EARLY_STOPPING_MIN_DELTA:
            best_val_loss = val_loss
            patience_counter = 0
        else:
            patience_counter += 1
            if EARLY_STOPPING_ENABLED and patience_counter >= EARLY_STOPPING_PATIENCE:
                print(f"Early stopping at epoch {epoch + 1} (best val_loss={best_val_loss:.4f})")
                break

    model.load_state_dict(best_accuracy_state)
    print(
        f"Restored best validation-accuracy checkpoint from epoch {best_accuracy_epoch} "
        f"(val_accuracy={best_val_accuracy:.4f})."
    )

    reserved_loss = None
    reserved_accuracy = None
    if reserved_loader is not None:
        reserved_loss, reserved_accuracy = run_epoch(model, reserved_loader, device, criterion, optimizer=None)
        print(f"Reserved holdout accuracy: {reserved_accuracy:.4f}")

        y_pred, y_true = predict_all(model, reserved_loader, device)
        cm = confusion_matrix(y_true, y_pred)
        plot_confusion_matrix(cm, class_names, title="ImageWoof_Confusion_Matrix")

    save_export_artifacts(
        model=model,
        num_classes=len(class_names),
        representative_paths=train_paths,
        class_names=class_names,
        input_width=INPUT_WIDTH,
        input_height=INPUT_HEIGHT,
        output_dir=GEN_DIR,
        firmware_dir=FIRMWARE_DIR,
        rgb565=RGB565_INPUT,
        arch=ARCH,
    )

    if EVALUATE_RESERVED:
        export_reserved_holdout(
            image_paths=reserved_paths,
            labels=reserved_labels,
            class_names=class_names,
            output_dir=OUTPUT_EDGE_DIR,
            model_width=INPUT_WIDTH,
            model_height=INPUT_HEIGHT,
            upload_width=UPLOAD_WIDTH,
            upload_height=UPLOAD_HEIGHT,
        )

    write_json(
        GEN_DIR / "training_metadata.json",
        {
            "dataset_root": str(DATASET_ROOT),
            "arch": ARCH,
            "imagenet_pretrained": ARCH != CUSTOM_ARCH,
            "random_seed": RANDOM_SEED,
            "input_width": INPUT_WIDTH,
            "input_height": INPUT_HEIGHT,
            "input_preprocessing": "cover resize, centre crop" + (", RGB565 round trip" if RGB565_INPUT else ""),
            "rgb565_input": RGB565_INPUT,
            "batch_size": BATCH_SIZE,
            "validation_split": VALIDATION_SPLIT,
            "epochs": EPOCHS,
            "epochs_completed": len(history["loss"]),
            "initial_learning_rate": INITIAL_LEARNING_RATE,
            "weight_decay": WEIGHT_DECAY,
            "label_smoothing": LABEL_SMOOTHING,
            "class_weight_mode": CLASS_WEIGHT_MODE,
            "num_workers": NUM_WORKERS,
            "reserved_evaluation_enabled": EVALUATE_RESERVED,
            "early_stopping_enabled": EARLY_STOPPING_ENABLED,
            "class_names": class_names,
            "history": history,
            "checkpoint_selection_metric": "val_accuracy",
            "best_val_accuracy": float(best_val_accuracy),
            "best_val_accuracy_epoch": best_accuracy_epoch,
            "reserved_accuracy": float(reserved_accuracy) if reserved_accuracy is not None else None,
            "reserved_loss": float(reserved_loss) if reserved_loss is not None else None,
            "distillation_teacher": "keras_resnet50_imagenet" if DISTILLATION_WEIGHT > 0.0 else None,
            "distillation_weight": DISTILLATION_WEIGHT,
            "distillation_temperature": DISTILLATION_TEMPERATURE,
        },
    )

    print(f"DONE. Model checkpoint saved to {GEN_DIR / 'model_checkpoint.pt'}.")
    print(f"Run export_tflite.py (Linux/Docker, see README) to produce outputs from {GEN_DIR}.")


if __name__ == "__main__":
    main()
