#!/bin/bash
# Entrypoint script for nRF Connect SDK container
# Automatically initializes West and drops to shell

set -e

WORKSPACE="/workspace"
SDK_DIR="$WORKSPACE/ncs"

# Check if SDK exists and needs West initialization
if [ -d "$SDK_DIR" ] && [ ! -f "$SDK_DIR/west.yml" ]; then
    echo "Initializing West for nRF Connect SDK..."
    cd "$SDK_DIR"
    west update
    echo "West initialization complete."
    echo ""
fi

# Check if user has a project in /workspace/app
if [ -d "$WORKSPACE/app" ] && [ ! -d "$WORKSPACE/build" ]; then
    echo "Setting up build directory..."
    mkdir -p "$WORKSPACE/build"
fi

echo "nRF Connect SDK Development Environment"
echo "========================================"
echo ""
echo "Workspace: $WORKSPACE"
echo "SDK: $SDK_DIR"
echo ""
echo "To build for Thingy:53:"
echo "  cd /workspace/app && west build -b thingy53_nrf5340_cpuapp"
echo ""
echo "To start a new project:"
echo "  cp -r /workspace/ncs/samples/hello_world /workspace/app"
echo "  cd /workspace/app && west build -b thingy53_nrf5340_cpuapp"
echo ""
echo "Type 'exit' to leave the container."
echo ""

# Drop to interactive shell
exec /bin/bash
