# nRF Connect SDK development environment for Thingy:53
# Based on Nordic's official SDK image
FROM ghcr.io/nrfconnect/sdk:v2.5.2

# Set up working directory
WORKDIR /workspace

# Install additional dependencies for TFLite
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3-pip \
    git \
    && rm -rf /var/lib/apt/lists/*

# Install Python packages for model conversion
RUN pip3 install tensorflow==2.15.0 numpy==1.26.2

# Create workspace structure
RUN mkdir -p /workspace/app /workspace/build /workspace/models

# Set up volume for source code
VOLUME /workspace

# Default command - start shell
CMD ["/bin/bash"]
