# PyTorch (CPU) training environment for ImageWoof.
# On a machine with a ROCm-supported AMD GPU, train natively on the host instead
# (see README) so ROCm torch wheels can access the GPU; this container stays CPU-only.
FROM python:3.10-slim

WORKDIR /workspace

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    git \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir torch torchvision --extra-index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt

COPY main.py .
COPY export_model.py .
COPY model_arch.py .
COPY dataset.py .
COPY distillation.py .
COPY utils.py .
COPY frames.py .

CMD ["python", "main.py"]
