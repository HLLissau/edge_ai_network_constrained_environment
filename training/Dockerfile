# TensorFlow/Keras training environment for embedded AI
# Use CPU-only base image (GPU support can be added if needed)
FROM python:3.10-slim

# Set working directory
WORKDIR /workspace

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    git \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy training scripts
COPY main.py .
COPY export_model.py .
COPY utils.py .

# Default command - run training
CMD ["python", "main.py"]
