Generated with AI

# ESP32 Camera Inference Application
This project Build upon components from "# Lab 2: Image Data Collection with ESP32-S3 Sense"


## Overview

This project runs on an ESP32-based board with a camera and performs real-time image inference using TensorFlow Lite Micro.

The application captures frames from the camera, preprocesses them, runs a face detection model, and if a face is detected, executes a second face identification model.

## Main Workflow

- `inference_wrapper.cpp` owns camera and model execution for the edge application
  - captures and preprocesses a frame
  - runs face detection and face identification
  - returns `No-face` or the identified person and confidence
- `main/edge_main.c` serializes the result and transmits it through LoRa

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

- `models.c` / `models.h`
  - contain embedded binary model arrays for the TFLite Micro models
  - define model constants such as `MODEL_NAME`, image dimensions, and class counts

## Key Constants

- Camera frame resolution: `FRAME_W = 320`, `FRAME_H = 240`
- Main model input size: `IMAGE_WIDTH = 48`, `IMAGE_HEIGHT = 48`
- Face ID model input size: `IMAGE_WIDTH2 = 64`, `IMAGE_HEIGHT2 = 64`
- Main model classes: `NUM_CLASSES = 1`
- Face ID classes: `NUM_CLASSES2 = 4`

## Build Notes

- The project uses ESP-IDF with `CMakeLists.txt` and `idf_component.yml`
- Model binaries are compiled into the application via `models.c`

## Files

- `camera.*` - camera setup and capture logic
- `image_preprocess.*` - frame conversion and quantization pipeline
- `inference.*` - primary model loading and prediction
- `face_id_inference.*` - face identity recognition model support
- `camera_stream.*` - debug frame streaming over USB
- `models.h` / `models.c` - embedded TFLite model definitions
