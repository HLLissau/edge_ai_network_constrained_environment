#!/bin/bash

mkdir -p gen

if command -v docker >/dev/null 2>&1; then
	if docker compose version >/dev/null 2>&1; then
		docker compose build && docker compose up
	elif command -v docker-compose >/dev/null 2>&1; then
		docker-compose build && docker-compose up
	else
		echo "Neither 'docker compose' nor 'docker-compose' is available."
		exit 1
	fi
else
	echo "Docker is not installed or not on PATH."
	exit 1
fi

echo ""
echo "Generated files in ./gen:"
ls -la gen
