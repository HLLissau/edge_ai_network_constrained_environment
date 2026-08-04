# nRF Connect SDK toolchain for Thingy:53
# OS-independent build environment
FROM ubuntu:22.04

# Avoid interactive prompts
ENV DEBIAN_FRONTEND=noninteractive

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    cmake \
    ninja-build \
    python3 \
    python3-pip \
    python3-venv \
    wget \
    gcc-arm-none-eabi \
    libnewlib-arm-none-eabi \
    && rm -rf /var/lib/apt/lists/*

# Install West (Zephyr's build tool)
RUN pip3 install west==1.2.0

# Install Python packages for TFLite model conversion
RUN pip3 install tensorflow==2.15.0 numpy==1.26.2

# Set up working directory
WORKDIR /workspace

# Create workspace structure
RUN mkdir -p /workspace/app /workspace/build /workspace/models

# Set environment variables
ENV ZEPHYR_TOOLCHAIN_VARIANT=gnuarmemb
ENV GNU_INSTALL_ROOT=/usr

# Auto-initialize West on first container start
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

# Set up volume for source code
VOLUME /workspace

# Default command - run entrypoint
CMD ["/entrypoint.sh"]
