#!/bin/bash

# Create the /gen directory if it doesn't exist
sudo mkdir -p /gen
sudo chown -R $USER:$USER /gen

# Build and run the training container
docker-compose build && docker-compose up

# After training, show the generated files
echo ""
echo "Generated files in /gen:"
ls -la /gen
