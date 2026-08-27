import numpy as np
import os
import tensorflow as tf
import keras

from sklearn.model_selection import train_test_split
from sklearn.metrics import confusion_matrix
from sklearn.utils.class_weight import compute_class_weight

from keras.models import Sequential
from keras.layers import Input, Conv2D, MaxPooling2D, Flatten, Dense, Dropout
from keras.callbacks import EarlyStopping
from keras.optimizers import Adam

from export_model import  export_model2_to_tflite
from utils import inspect_data, plot_confusion_matrix


# --------------------------------------------------
# CONFIG
# --------------------------------------------------
os.environ["TF_CPP_MIN_LOG_LEVEL"] = "2"
tf.get_logger().setLevel("ERROR")

WIDTH = 48
HEIGHT = 48
CHANNELS = 3

ID_WIDTH = 96
ID_HEIGHT = 96
ID_CHANNELS = 3

MAX_IMAGES_PER_CLASS = 10000
IDENTITY_UNKNOWN_FACE_MAX_IMAGES = 400
FACE_DETECTOR_UNKNOWN_FACE_MAX_IMAGES = 500
NO_FACE_MAX_IMAGES = 10000
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png")
BATCH_SIZE = 16
RANDOM_SEED = 42
BALANCE_IDENTITY_CLASSES = False

IDENTITY_CLASSES = (
    ("Harald", "./images/data/Harald"),
    ("Lucas", "./images/data/Lucas"),
    ("Soren", "./images/data/Soren"),
    ("Face", "./images/data/images/Faces"),
)
IDENTITY_NAMES = [c[0] for c in IDENTITY_CLASSES]
TRAINED_MODELS_DIR = "../TrainedModels"
# --------------------------------------------------
# IMAGE LOADING
# --------------------------------------------------


def load_image(path, width=WIDTH, height=HEIGHT):
    # simulate int8 quantization + dequantization
    def quant_noise(x):
        x = tf.round(x * 127.0) / 127.0
        return x

    img = keras.utils.load_img(
        path,
        color_mode="rgb",
    )
    src_w, src_h = img.size
    crop_w = min(width, src_w)
    crop_h = min(height, src_h)
    left = (src_w - crop_w) // 2
    top = (src_h - crop_h) // 2
    img = img.crop((left, top, left + crop_w, top + crop_h))
    if img.size != (width, height):
        img = img.resize((width, height))
    img = keras.utils.img_to_array(img)
    img = img / 255.0
    return quant_noise(
        img
    )  # add noise to simulate quantization effects during training


# --------------------------------------------------
# DATASET LOADER
# --------------------------------------------------
def load_dataset(class_def, width=WIDTH, height=HEIGHT):
    image_paths = []
    labels = []
    class_files = []
    rng = np.random.default_rng(RANDOM_SEED)

    for label, (name, directory) in enumerate(class_def):
        print(f"Scanning {name}...")

        files = [
            f for f in sorted(os.listdir(directory)) if f.lower().endswith(IMAGE_EXTENSIONS)
        ]
        max_images = (
            IDENTITY_UNKNOWN_FACE_MAX_IMAGES
            if name == "Face"
            else MAX_IMAGES_PER_CLASS
        )
        rng.shuffle(files)
        files = files[:max_images]
        class_files.append((label, name, directory, files))

    if BALANCE_IDENTITY_CLASSES:
        target_count = min(len(files) for _, _, _, files in class_files)
        print(f"Balancing identity classes to {target_count} images each")
    else:
        target_count = None

    for label, name, directory, files in class_files:
        if target_count is not None:
            files = files[:target_count]

        for f in files:
            image_paths.append(os.path.join(directory, f))
            labels.append(label)

        print(f"Loaded {len(files)} {name} images")

    x = np.array(
        [load_image(p, width=width, height=height) for p in image_paths],
        dtype=np.float32,
    )
    y = np.array(labels, dtype=np.int32)

    return train_test_split(
        x,
        y,
        test_size=0.2,
        random_state=RANDOM_SEED,
        shuffle=True,
        stratify=y,
    )


# --------------------------------------------------
# FACE DETECTOR DATASET
# --------------------------------------------------
def load_face_detector_dataset(width=WIDTH, height=HEIGHT):
    image_paths = []
    labels = []
    rng = np.random.default_rng(RANDOM_SEED)

    print("Loading FACE data...")
    for name, directory in IDENTITY_CLASSES:
        files = [
            f for f in sorted(os.listdir(directory)) if f.lower().endswith(IMAGE_EXTENSIONS)
        ]
        max_images = (
            FACE_DETECTOR_UNKNOWN_FACE_MAX_IMAGES
            if name == "Face"
            else MAX_IMAGES_PER_CLASS
        )
        rng.shuffle(files)
        files = files[:max_images]

        for f in files:
            image_paths.append(os.path.join(directory, f))
            labels.append(0)

    print("Loading NOT_FACE data...")

    not_face_dirs = ["./images/data/images/No_Faces"]

    for directory in not_face_dirs:
        files = sorted(os.listdir(directory))[:NO_FACE_MAX_IMAGES]

        for f in files:
            if f.lower().endswith(IMAGE_EXTENSIONS):
                image_paths.append(os.path.join(directory, f))
                labels.append(1)

    x = np.array(
        [load_image(p, width=width, height=height) for p in image_paths],
        dtype=np.float32,
    )
    y = np.array(labels, dtype=np.int32)

    return train_test_split(
        x,
        y,
        test_size=0.2,
        random_state=RANDOM_SEED,
        shuffle=True,
        stratify=y,
    )


# --------------------------------------------------
# MODELS
# --------------------------------------------------
def build_face_model():
    model = Sequential(
        [
            Input(shape=(HEIGHT, WIDTH, CHANNELS)),
            Conv2D(8, (3, 3), activation="relu"),
            MaxPooling2D(2, 2),
            Conv2D(16, (3, 3), activation="relu"),
            MaxPooling2D(2, 2),
            Conv2D(16, (3, 3), activation="relu"),
            MaxPooling2D(2, 2),
            Flatten(),
            Dropout(0.2),
            Dense(1, activation="sigmoid"),
        ]
    )

    model.compile(
        optimizer=Adam(0.001), loss="binary_crossentropy", metrics=["accuracy"]
    )

    return model


def build_identity_model(num_classes):
    model = Sequential(
        [
            Input(shape=(ID_HEIGHT, ID_WIDTH, ID_CHANNELS)),
            Conv2D(8, (3, 3), activation="relu"),
            MaxPooling2D(2, 2),
            Conv2D(16, (3, 3), activation="relu"),
            MaxPooling2D(2, 2),
            Conv2D(16, (3, 3), activation="relu"),
            MaxPooling2D(2, 2),
            # Conv2D(32, (3,3), activation='relu'),
            # MaxPooling2D(2,2),
            Flatten(),
            Dropout(0.3),
            Dense(num_classes, activation="softmax"),
        ]
    )

    model.compile(
        optimizer=Adam(0.001),
        loss="sparse_categorical_crossentropy",
        metrics=["accuracy"],
    )

    return model


# --------------------------------------------------
# TRAINING
# --------------------------------------------------
def train(model, x_train, y_train, x_val, y_val, class_weight=None):
    model.fit(
        x_train,
        y_train,
        validation_data=(x_val, y_val),
        epochs=50,
        batch_size=BATCH_SIZE,
        callbacks=[EarlyStopping(patience=8, restore_best_weights=True)],
        class_weight=class_weight,
        verbose=1,
    )
    return model


def make_class_weights(y_train):
    classes = np.unique(y_train)
    weights = compute_class_weight(
        class_weight="balanced",
        classes=classes,
        y=y_train,
    )
    return dict(zip(classes, weights))


# --------------------------------------------------
# EVALUATION
# --------------------------------------------------
def evaluate_binary(model, x_test, y_test):
    probs = model.predict(x_test)
    preds = (probs > 0.5).astype(int).flatten()

    cm = confusion_matrix(y_test, preds)
    print("\nFACE DETECTOR CONFUSION MATRIX:\n", cm)
    plot_confusion_matrix(cm, ["FACE", "NOT_FACE"], title="Face Detector Confusion Matrix")


def evaluate_multiclass(model, x_test, y_test):
    probs = model.predict(x_test)
    preds = np.argmax(probs, axis=1)

    cm = confusion_matrix(y_test, preds)
    print("\nIDENTITY MODEL CONFUSION MATRIX:\n", cm)
    plot_confusion_matrix(cm, IDENTITY_NAMES, title="Identity Model Confusion Matrix")  

# --------------------------------------------------
# MAIN
# --------------------------------------------------
if __name__ == "__main__":
    os.makedirs("gen", exist_ok=True)

    # -------------------------------
    # STAGE 1
    # -------------------------------
    print("\n=== STAGE 1: FACE DETECTOR ===")
    x_train, x_test, y_train, y_test = load_face_detector_dataset(
        width=WIDTH, height=HEIGHT
    )
    x_train, x_val, y_train, y_val = train_test_split(
        x_train,
        y_train,
        test_size=0.1,
        random_state=RANDOM_SEED,
        stratify=y_train,
    )
    face_model = build_face_model()
    face_model = train(face_model, x_train, y_train, x_val, y_val)
    evaluate_binary(face_model, x_test, y_test)

    # -------------------------------
    # STAGE 2
    # -------------------------------
    print("\n=== STAGE 2: IDENTITY MODEL ===")
    x_train2, x_test2, y_train2, y_test2 = load_dataset(
        IDENTITY_CLASSES, width=ID_WIDTH, height=ID_HEIGHT
    )
    x_train2, x_val2, y_train2, y_val2 = train_test_split(
        x_train2,
        y_train2,
        test_size=0.1,
        random_state=RANDOM_SEED,
        stratify=y_train2,
    )
    identity_model = build_identity_model(len(IDENTITY_CLASSES))
    class_weight = make_class_weights(y_train2)
    print(f"Identity class weights: {class_weight}")
    identity_model = train(
        identity_model,
        x_train2,
        y_train2,
        x_val2,
        y_val2,
        class_weight=class_weight,
    )
    evaluate_multiclass(identity_model, x_test2, y_test2)

    #  EXPORT models to TFLite and generate C header/source files for ESP32 deployment
    export_model2_to_tflite(
        face_model,
        identity_model,
        x_train,
        x_train2,
        name="models",
        c_path=TRAINED_MODELS_DIR + "/models.c",

        h_path=TRAINED_MODELS_DIR + "/models.h",
    )
    evaluate_multiclass(identity_model, x_test2, y_test2)
    print("\nDONE")
