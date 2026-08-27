Generated with AI

# ESP32 Camera Inference Application
This project Build upon components from "# Lab 2: Image Data Collection with ESP32-S3 Sense"


## Overview

This project runs on an ESP32-based board with a camera and performs real-time image inference using TensorFlow Lite Micro.

The application captures frames from the camera, preprocesses them, runs a face detection model, and if a face is detected, executes a second face identification model.

## Main Workflow

- `main.cpp`
  - `setup()`
    - initializes NVS and USB serial JTAG
    - allocates PSRAM buffers for camera frames, RGB buffers, resized images, and quantized model inputs
    - initializes the camera hardware
    - initializes the main inference model and the face ID model
    - waits for the user to send `S` over USB to start processing
  - `loop()`
    - captures a single RGB565 frame from the camera
    - preprocesses the frame into two quantized int8 tensors:
      - one for the face detection model (`48x48` (IMAGE_WIDTH x IMAGE_HEIGHT)) and
      - one for the face ID model (`64x64`(IMAGE_WIDTH2 x IMAGE_HEIGHT2))
    - runs the binary face detection model
    - if a face is detected, runs the face ID model and reports the identified person
    - optionally streams raw frame data over USB when `DEBUG_MODE` is enabled

## Code Modules

- `camera.h` / `camera.cpp`
  - configures the ESP32 camera driver for RGB565 capture at `320x240`
  - provides `camera_init()` and `camera_capture_frame()` to acquire raw frames

- `image_preprocess.h` / `image_preprocess.cpp`
  - converts RGB565 frames to RGB888
  - performs center cropping to the target model sizes
  - quantizes pixel values from `[0,255]` into int8 using the configured scale and zero point

- `inference.h` / `inference.cpp`
  - initializes the primary TensorFlow Lite Micro interpreter for the main model
  - loads `MODEL_NAME` from `models.h`
  - provides interfaces to set quantized input data and run inference
  - supports binary prediction via `inference_predict_binary()`

- `face_id_inference.h` / `face_id_inference.cpp`
  - initializes a second TFLite Micro interpreter for face identity classification
  - loads `MODEL_NAME2` from `models.h`
  - provides direct int8 input setting and prediction output
  - evaluates the highest scoring face ID class

- `camera_stream.h` / `camera_stream.cpp`
  - optional frame streamer for USB serial output
  - sends frames in chunks with a fixed preamble, useful for debugging

- `models.c` / `models.h`
  - contain embedded binary model arrays for the TFLite Micro models
  - define model constants such as `MODEL_NAME`, image dimensions, and class counts

## Key Constants

- Camera frame resolution: `FRAME_W = 320`, `FRAME_H = 240`
- Main model input size: `IMAGE_WIDTH = 48`, `IMAGE_HEIGHT = 48`
- Face ID model input size: `IMAGE_WIDTH2 = 64`, `IMAGE_HEIGHT2 = 64`
- Main model classes: `NUM_CLASSES = 1`
- Face ID classes: `NUM_CLASSES2 = 4`

## USB Interaction

- After initialization, the firmware prints `Send 'S' to start.`
- The application waits for the `S` character to begin inference loops
- Results are written back via USB serial JTAG

## Build Notes

- The project uses ESP-IDF with `CMakeLists.txt` and `idf_component.yml`
- Model binaries are compiled into the application via `models.c`

## Files

- `main.cpp` - application entry and main processing loop
- `camera.*` - camera setup and capture logic
- `image_preprocess.*` - frame conversion and quantization pipeline
- `inference.*` - primary model loading and prediction
- `face_id_inference.*` - face identity recognition model support
- `camera_stream.*` - debug frame streaming over USB
- `models.h` / `models.c` - embedded TFLite model definitions
