#!/bin/bash
set -e

echo "Waiting for Postgres shards to be ready..."
# In a real system you would poll with pg_isready; for the demo a fixed sleep is enough.
sleep 15

echo "Ensuring sample dataset is loaded (if metadata is missing)..."
python -m app.sample_data_loader || echo "Sample data load failed (this is OK if you've already uploaded a dataset)."

echo "Starting API server..."
uvicorn app.main:app --host 0.0.0.0 --port 8000
