# Custom Distributed DBMS & Query Engine (Dockerised Demo)

This project is a small end-to-end *custom distributed DBMS* demo:

- Data is stored in **two Postgres shards** plus one **baseline** Postgres node.
- A **Python/FastAPI coordinator** acts as a custom DBMS and query engine.
- You can:
  - Upload a **CSV (e.g. Kaggle) dataset**, which is automatically partitioned across shards.
  - Run a **limited SQL subset** against either the distributed engine or the baseline DB.
  - Perform **CRUD** operations via JSON.
  - Run **benchmarks** that compare:
    - Baseline (single DB)
    - Distributed naive (scatter to all shards)
    - Distributed optimized (shard pruning on partition key)

The focus is on *how* the custom distributed engine works: sharding, query routing, shard pruning, and comparison against a non-distributed baseline.

## Architecture

- `baseline-db` – a single Postgres instance that holds the full dataset.
- `shard1-db`, `shard2-db` – Postgres shards; each row lives on exactly one shard.
- `coordinator` – FastAPI app that:
  - Ingests CSV datasets and builds a table schema.
  - Writes every row to the baseline DB and to exactly one shard (hash-partitioned by synthetic `id`).
  - Exposes:
    - CRUD endpoints on the logical table.
    - A SQL console for a restricted subset of `SELECT`.
    - Benchmark endpoints.

Partitioning strategy:

- A synthetic `id BIGSERIAL` primary key is created.
- Partition key is `id`.
- Shard index = `stable_hash(str(id)) % SHARD_COUNT`, using SHA-256 (stable across runs).

## Requirements

- Docker + Docker Compose (works on Apple Silicon / M1, since all images are multi-arch).

## Quick start

```bash
cd custom_distributed_dbms
./scripts/build_and_run.sh
```

Then open: <http://localhost:8000>

On first start:

- The coordinator waits for Postgres to be ready.
- It loads a small synthetic `orders` dataset from `data/sample_orders.csv` (unless a dataset already exists).

## UI overview

At <http://localhost:8000> you get a minimal dashboard:

1. **Dataset & Sharding**
   - Shows current table, columns, partition column, and approximate row count.
   - Upload a CSV (`/dataset/upload`): the coordinator:
     - Infers column types (BIGINT / DOUBLE PRECISION / TEXT).
     - Creates tables on baseline and shards.
     - Inserts rows into baseline and the correct shard.
   - Reload bundled sample dataset (`/dataset/load-sample`).

2. **CRUD**
   - `POST /rows` – create a row by sending JSON for all non-id columns.
   - `GET /rows/{id}` – fetch a row (routed to the correct shard).
   - `PUT /rows/{id}` – update selected columns (propagated to shard + baseline).
   - `DELETE /rows/{id}` – delete from shard + baseline.
   - `GET /rows?limit=...` – list rows from the baseline DB.

3. **SQL Query Console**
   - `POST /query/execute` with body:
     ```json
     { "sql": "SELECT * FROM orders WHERE id = 1;", "mode": "distributed_optimized" }
     ```
   - Modes:
     - `distributed_optimized` – parse the query, detect `WHERE id = ...`, and send to **only the relevant shard**.
     - `distributed_naive` – run the same query on **all shards** and merge results (scatter/gather).
     - `baseline` – run the query on the baseline DB.
     - `compare` – run all three and return timing summaries.
   - Supported SQL subset:
     - `SELECT ... FROM <table>`
     - Optional single `WHERE column = literal` / `<` / `>`.
     - `SELECT COUNT(*) ...` for aggregation.

4. **Benchmarks**
   - `POST /benchmark/full-scan` – runs `SELECT COUNT(*) FROM <table>` multiple times on:
     - baseline
     - distributed naive
     - distributed optimized
   - `POST /benchmark/pruning` – picks a real `id` from the dataset and runs:
     - `SELECT * FROM <table> WHERE id = <sample_id>;`
     - Measures:
       - baseline (single DB)
       - distributed naive (scatter to all shards)
       - distributed optimized (one shard only)

You can also run them from the host:

```bash
./scripts/run_benchmarks.sh
```

## Using a Kaggle dataset

1. Download a Kaggle dataset as a CSV.
2. Start the stack with `./scripts/build_and_run.sh`.
3. Open `http://localhost:8000`.
4. Use the **Upload CSV dataset** form to upload the file.
5. Wait for ingestion to finish (status will show basic info).
6. Query it in the SQL console, e.g.:

   ```sql
   SELECT COUNT(*) FROM dataset;
   SELECT * FROM dataset WHERE id = 42;
   ```

   (The table name is `dataset` for uploads; you can change this in the code if desired.)

## Where is the "custom DBMS" logic?

- `coordinator/app/dataset_ingest.py`
  - Infers schema from CSV.
  - Creates tables on all nodes.
  - Handles hash partitioning and dual-writes (baseline + shard).

- `coordinator/app/query_engine.py`
  - Very small SQL parser for a restricted subset.
  - Recognises `WHERE <partition_column> = value` and does **shard pruning**.
  - Implements:
    - Distributed naive execution.
    - Distributed optimized execution.
    - Baseline execution.
  - Aggregates `COUNT(*)` across shards.

- `coordinator/app/crud.py`
  - Shows how to treat the cluster like a single logical table:
    - Compute shard from `id`.
    - Route reads/writes to the correct shard plus baseline.

- `coordinator/app/benchmark.py`
  - Replays representative queries across the three engines and reports latency.

This is intentionally compact but structurally similar to a real distributed DBMS:
you have a coordinator, a catalog/metadata layer, a query planner (albeit tiny),
execution engines (per shard) and a baseline to compare against.

## Stopping everything

```bash
./scripts/stop_all.sh
```

This shuts down containers and removes their volumes.
