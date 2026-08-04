#!/bin/bash
# nRF Connect SDK Development Environment - Setup Script
# Automates SDK clone, Docker build, and container startup

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SDK_DIR="$SCRIPT_DIR/ncs"
SDK_REPO="https://github.com/nrfconnect/sdk-nrf.git"
SDK_BRANCH="v2.5.2"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Function to print status
status() {
    echo -e "${GREEN}[+]${NC} $1"
}

warning() {
    echo -e "${YELLOW}[!]${NC} $1"
}

error() {
    echo -e "${RED}[-]${NC} $1"
}

# Check if Docker is installed
check_docker() {
    if ! command -v docker &> /dev/null; then
        error "Docker is not installed. Please install Docker first."
        error "Download from: https://www.docker.com/get-started"
        exit 1
    fi
    if ! docker info &> /dev/null; then
        error "Docker daemon is not running. Please start Docker."
        exit 1
    fi
    status "Docker is running"
}

# Check if Docker Compose is available
check_docker_compose() {
    if ! command -v docker-compose &> /dev/null; then
        warning "docker-compose not found, trying docker compose (v2)"
        DOCKER_COMPOSE_CMD="docker compose"
    else
        DOCKER_COMPOSE_CMD="docker-compose"
    fi
}

# Clone or update nRF Connect SDK
setup_sdk() {
    if [ -d "$SDK_DIR/.git" ]; then
        status "nRF Connect SDK already cloned"
        cd "$SDK_DIR"
        git fetch --depth 1 origin "$SDK_BRANCH"
        git checkout "$SDK_BRANCH"
        git submodule update --init --recursive --depth 1
        status "SDK updated to $SDK_BRANCH"
    else
        status "Cloning nRF Connect SDK (this may take a while, ~2GB)..."
        git clone --recurse-submodules --depth 1 --branch "$SDK_BRANCH" \
            "$SDK_REPO" "$SDK_DIR"
        status "nRF Connect SDK cloned successfully"
    fi
}

# Build Docker image
build_docker() {
    status "Building Docker image..."
    cd "$SCRIPT_DIR"
    if [ "$DOCKER_COMPOSE_CMD" = "docker-compose" ]; then
        docker-compose build
    else
        docker compose build
    fi
    status "Docker image built successfully"
}

# Start development container
start_container() {
    status "Starting development container..."
    cd "$SCRIPT_DIR"
    if [ "$DOCKER_COMPOSE_CMD" = "docker-compose" ]; then
        docker-compose run --rm nrf-develop
    else
        docker compose run --rm nrf-develop
    fi
}

# Initialize West in container
init_west() {
    status "Initializing West (first run only)..."
    echo "This will run automatically inside the container."
    echo "If this is your first time, it may take a moment."
}

# Check for nRF Command Line Tools (for flashing)
check_flashing_tools() {
    if ! command -v nrfjprog &> /dev/null; then
        warning "nRF Command Line Tools not found on host machine"
        warning "You will need to install it for flashing:"
        warning "  Download from: https://www.nordicsemi.com/Products/Development-tools/nRF-Command-Line-Tools"
    else
        status "nRF Command Line Tools found - flashing will work"
    fi
}

# Main function
main() {
    echo "============================================"
    echo "  nRF Connect SDK Development Environment"
    echo "  Thingy:53 Setup Script"
    echo "============================================"
    echo ""

    check_docker
    check_docker_compose
    check_flashing_tools
    echo ""

    case "$1" in
        setup|s)
            setup_sdk
            build_docker
            echo ""
            status "Setup complete!"
            echo ""
            echo "To start developing, run: $0 run"
            ;;
        build|b)
            build_docker
            ;;
        run|r|start)
            setup_sdk
            build_docker
            start_container
            ;;
        shell|sh)
            start_container
            ;;
        flash|f)
            if command -v nrfjprog &> /dev/null; then
                status "Flashing firmware..."
                cd "$SCRIPT_DIR/build/zephyr" 2>/dev/null || \
                    { error "Build directory not found. Build your firmware first."; exit 1; }
                nrfjprog --program zephyr.hex -f NRF53 --chiperase
                nrfjprog --reset -f NRF53
                status "Firmware flashed successfully!"
            else
                error "nRF Command Line Tools not installed. Cannot flash."
                exit 1
            fi
            ;;
        *)
            echo "Usage: $0 {setup|build|run|shell|flash}"
            echo ""
            echo "Commands:"
            echo "  setup   - Clone SDK and build Docker image"
            echo "  build   - Build Docker image only"
            echo "  run     - Full setup and start container"
            echo "  shell   - Start container only"
            echo "  flash   - Flash firmware to connected Thingy:53"
            echo ""
            echo "Quick start: $0 run"
            exit 1
            ;;
    esac
}

main "$@"
