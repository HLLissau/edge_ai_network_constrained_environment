# Training Environment

Docker-based training environment for embedded AI models.

## Quick Start

### Build the image
```bash
docker build -t thesis-training .
```

### Run with local volume mount
```bash
docker run -it --rm \
  -v ${PWD}/notebooks:/workspace/notebooks \
  -v ${PWD}/data:/workspace/data \
  -v ${PWD}/models:/workspace/models \
  --name training-container \
  thesis-training
```

### Run Jupyter Lab (optional)
```bash
docker run -it --rm \
  -p 8888:8888 \
  -v ${PWD}:/workspace \
  --name jupyter-container \
  thesis-training \
  pip install jupyterlab && jupyter lab --no-browser --ip=0.0.0.0 --port=8888
```

## Converting Keras Models to TFLite

After training, convert your model for embedded deployment:

```python
import tensorflow as tf

# Load your trained Keras model
model = tf.keras.models.load_model('my_model.h5')

# Convert to TensorFlow Lite
converter = tf.lite.TFLiteConverter.from_keras_model(model)
tflite_model = converter.convert()

# Save for embedded deployment
with open('model.tflite', 'wb') as f:
    f.write(tflite_model)
```

## Adding GPU Support

If you have NVIDIA GPU support, use `tensorflow:2.15.0-gpu` base image instead.
