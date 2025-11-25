#!/bin/bash
set -e
echo "Full-scan benchmark:"
curl -s -X POST "http://localhost:8000/benchmark/full-scan?iterations=5"
echo
echo
echo "Pruning benchmark:"
curl -s -X POST "http://localhost:8000/benchmark/pruning?iterations=5"
echo
