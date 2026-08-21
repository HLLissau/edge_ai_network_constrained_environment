# Dockerfile for Laptop Communication Pipeline
# Python application with PostgreSQL client

FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Install system dependencies for serial port access
RUN apt-get update && apt-get install -y \
    gcc \
    python3-dev \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first for better caching
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY src/ ./src/

# Create directory for serial device pass-through
RUN mkdir -p /dev/shm

# Expose port for potential future API
EXPOSE 5000

# Default command
CMD ["python", "src/receiver.py"]
