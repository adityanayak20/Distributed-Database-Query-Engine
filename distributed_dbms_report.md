# Custom Distributed DBMS & Query Engine – Study Guide

> **Goal of this project:**  
> Build a *custom* distributed database and query engine on top of three shard nodes and one baseline PostgreSQL database, then compare query performance and behavior against a traditional single-database setup.

This guide explains the project in **simple, practical language** so you can read it like a study note or mini textbook.

It covers:

- The **problem statement** – why distributed databases exist at all.
- How a **traditional single database** behaves and where it struggles.
- The **system design** of your custom distributed DBMS.
- A walkthrough of **each major file and component** in the codebase.
- How to **run the system** with both synthetic (preloaded) data and your own CSV data.
- How to **run benchmarks** and interpret the performance metrics.
- Ideas for **future improvements** you can mention in a viva, report, or interview.

---

## 1. Problem statement (plain English)

Real applications generate **a lot of data** and **a lot of queries**:

- Large web apps have **millions of users**.
- Analytics dashboards run **heavy aggregate queries**.
- Latency expectations are **low** – users don’t like to wait.

A **single database server** (one big machine running one DB instance) eventually hits limits:

- CPU and RAM are fully used.
- A single disk is too slow.
- One machine is a **single point of failure**.

**Distributed databases** solve this by spreading the data and the queries across **multiple nodes**:

- Data is **sharded** or partitioned across nodes.
- A **coordinator** or **query router** decides which node should handle each query.
- Many queries can be run **in parallel** across shards.

This project does exactly that:

- You build a **coordinator service** that acts as a *mini DBMS and query engine*.
- You run **three shard nodes**, each storing a subset of the data.
- You keep a **baseline PostgreSQL** database to represent the “traditional single database”.
- You implement **query routing and a small SQL dialect**.
- You measure **performance differences** between:
  - the distributed cluster, and  
  - the single Postgres instance.

---

## 2. Traditional vs distributed architecture

### 2.1 Traditional system (single database)

A typical single-node setup looks like this:

```text
+------------------+         +-------------------------+
|  Client (UI)     |  HTTP   |  Application / API      |
|  Browser / App   +--------->  (business logic)       |
+------------------+         +------------+------------+
                                           |
                                           | SQL queries
                                           v
                               +-----------+-----------+
                               |  Single Database      |
                               |  (PostgreSQL / etc.)  |
                               +-----------------------+
```

**Pros:**
- Simple to reason about.
- ACID guarantees handled by one engine.
- Easy to develop on a laptop.

**Cons (for large scale):**
- Limited horizontal scalability (hard to add more CPU once one machine is maxed out).
- Single point of failure – if that DB dies, the whole app dies.
- Large tables → full scans get slower and slower.

### 2.2 Your system (distributed cluster with baseline)

Your project keeps the traditional database as a **baseline for fairness**, but adds a whole **distributed layer** beside it.

Conceptually:

```text
          (Browser UI)
+-----------------------------+
|  HTML + JS front-end        |       You use this to:  
|  - Generate synthetic data  |       - generate data
|  - Upload CSVs              |       - run SQL queries
|  - Run benchmarks           |       - view metrics
+--------------+--------------+
               |
               | HTTP (REST / JSON)
               v
   +-----------+----------------------------------------+
   | Distributed DBMS Coordinator (FastAPI + Python)   |
   | - Query parsing (mini SQL engine)                 |
   | - Sharding logic (id → node)                      |
   | - Fan-out + merge for scans and aggregates        |
   | - CRUD API over logical "orders" table            |
   | - Benchmark runner (cluster vs PostgreSQL)        |
   +---------+------------------------+----------------+
             |                        |
     Writes & benchmarks           Writes & benchmarks
             v                        v
+------------+----------+    +--------+----------------+
| Baseline PostgreSQL   |    | Sharded Nodes (3x)      |
| - Full copy of data   |    | node1, node2, node3     |
| - "Traditional DB"    |    | - Each stores a shard   |
+-----------------------+    |   of the orders table   |
                             | - Simple FastAPI +      |
                             |   SQLite per node       |
                             +-------------------------+
```

In the repo you also get proper PNG diagrams (for reports / PPT):

- `system_architecture.png` – high-level view of the coordinator, shards, and baseline DB.
- `traditional_vs_distributed.png` – side-by-side comparison of architectures.

They’re generated programmatically so you can embed them in your PDF or slides.

---

## 3. High-level system design

### 3.1 Components

1. **Coordinator service (FastAPI, Python)**
   - Acts as a **custom DBMS**:
     - Parses a tiny SQL dialect.
     - Decides whether a query goes to **all nodes** or to a **single node**.
     - Runs equivalent queries on **baseline PostgreSQL** for comparison.
   - Provides:
     - REST API (`/api/*`).
     - HTML UI (`/` → `index.html` under `static`).
     - Benchmark endpoint (`/api/sql/benchmark`).

2. **Shard Nodes (3x, FastAPI + SQLite)**
   - Each node runs the same code (`node_app.py`).
   - Stores a subset of the `orders` table in its own `node_X.db` SQLite file.
   - Exposes internal APIs only the coordinator uses:
     - Insert / update / delete by `id`.
     - Range query for `total_value`.
     - Aggregate `SUM(total_value)` grouped by product.

3. **Baseline PostgreSQL**
   - Stores the same `orders` data as a single, non-sharded table.
   - Used for **“traditional” performance comparison**.
   - The coordinator talks directly to it with SQLAlchemy/psycopg2.

4. **Front-end (HTML + JS)**
   - Single page served from `static/index.html` by the coordinator.
   - Lets you:
     - Generate sample orders.
     - Upload CSVs.
     - Run SQL in both modes (distributed vs baseline).
     - Run benchmarks and view JSON output.

### 3.2 Sharding strategy

- Each order has a numeric `id` (integer primary key).
- Shard index = `id % NUM_NODES`.
- That means:
  - `id = 1` → node1
  - `id = 2` → node2
  - `id = 3` → node3
  - `id = 4` → node1 again, and so on.

This gives you:

- **Even data distribution** in expectation.
- A trivial, deterministic **routing function** in the coordinator.

### 3.3 Query engine behavior (important for viva)

You implement a small SQL engine that understands only a few patterns:

1. `SELECT * FROM orders WHERE id = 42;`
   - Recognized as a **point lookup on the shard key**.
   - Coordinator sends the query to **only one node**.
   - This is your **query optimization**: *shard pruning*.

2. `SELECT * FROM orders WHERE total_value > 500;`
   - This predicate is *not* on the shard key.
   - Coordinator **fans out** the same query to all nodes.
   - Then merges the returned rows.

3. ```sql
   SELECT product, SUM(total_value) as total_revenue
   FROM orders
   WHERE status = 'SHIPPED'
   GROUP BY product;
   ```
   - Coordinator sends an aggregate query to **every shard**.
   - Each shard returns `product, partial_sum`.
   - Coordinator sums the partial sums → final global result.

The same logical queries are also executed on **baseline PostgreSQL**, but there it’s just standard SQL on a single node.

---

## 4. Code walkthrough – what each part does

Assume you unzipped into a folder called `custom_distributed_db`.

### 4.1 Top-level files

#### `setup.sh`

- Convenience script to build and start everything.

What it does:

1. Checks if `docker` exists.
2. Checks for `docker compose` or `docker-compose`.
3. Runs `docker compose build` and then `docker compose up`.

On macOS / M‑series laptops you still need **Docker Desktop** installed manually first.

#### `docker-compose.yml`

- Defines all **services**:
  - `coordinator` (FastAPI, query engine, UI).
  - `node1`, `node2`, `node3` (shards with SQLite).
  - `baseline` (PostgreSQL).

Key ideas:

- All nodes and the coordinator share the same image (`backend`), but different `SERVICE_ROLE` env variable.
- Coordinator is exposed on port **8000** on your host.
- Baseline Postgres is exposed on **5432** if you want to inspect it manually.

### 4.2 Backend image (`backend/`)

#### `backend/Dockerfile`

- Builds a Python image that can act as either:
  - coordinator, or
  - shard node.

Main steps:

1. Install Python dependencies from `requirements.txt`.
2. Copy the `app/` package.
3. Run `python -m app.run` as the entrypoint, which decides role based on environment.

#### `backend/requirements.txt`

Contains core Python libraries:

- `fastapi`, `uvicorn[standard]` – web framework + ASGI server.
- `sqlalchemy`, `psycopg2-binary` – database access to Postgres.
- `httpx` – HTTP client used by coordinator to talk to nodes.
- `python-multipart` – for CSV uploads.
- `pydantic` – request/response models.

### 4.3 App package (`backend/app/`)

#### `run.py`

Tiny launcher that selects **which app to run**:

- Looks at `SERVICE_ROLE` environment variable:
  - `"coordinator"` → import `coordinator_app:app`
  - `"node"` → import `node_app:app`
- Launches uvicorn on the given `PORT` (default 8000).

This lets a single Docker image behave as either coordinator or shard node.

---

### 4.4 Shared data model – `models_shared.py`

Defines the **SQLAlchemy model** for a single table: `Order`

```python
class Order(Base):
    __tablename__ = "orders"
    id = Column(Integer, primary_key=True, index=True)
    customer_name = Column(String(255), nullable=False, index=True)
    product = Column(String(255), nullable=False, index=True)
    total_value = Column(Float, nullable=False, index=True)
    status = Column(String(50), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
```

This same structure is used:

- On shard nodes (backed by SQLite).
- On the baseline Postgres instance.

This keeps the schemas aligned for fair comparison.

### 4.5 Pydantic schemas – `schemas.py`

Defines the **REST API data shapes**:

- `OrderCreate` – inputs when creating a new order.
- `OrderUpdate` – optional fields for updates.
- `OrderRead` – outputs when reading orders.
- `ProductRevenue` – output for revenue aggregation per product.
- `SQLQueryRequest` / `SQLQueryResult` – the mini SQL engine I/O.
- `BenchmarkResult` – one result row in the benchmark output.

These are used both by coordinator and nodes for type-safe APIs.

---

### 4.6 Shard node internals – `node_app.py`

Implements the server that runs on **each shard node**:

- On startup:
  - Creates a SQLite database file (for example `/data/node_1.db`).
  - Creates the `orders` table if it doesn’t exist.

Key endpoints (all under `/internal/...` because they are not for end-users):

- `POST /internal/orders`  
  Insert a fully specified order (including `id` and `created_at`) – used by coordinator replication.

- `GET /internal/orders/{order_id}`  
  Fetch a single order by ID from the local shard.

- `PUT /internal/orders/{order_id}`  
  Update the full order (called by coordinator when logical update happens).

- `DELETE /internal/orders/{order_id}`  
  Delete from that shard.

- `GET /internal/orders/search`  
  Simple range / filter scan used for high-value queries.

- `GET /internal/orders/aggregate/revenue_by_product`  
  Returns `(product, sum(total_value))` for a given `status` *for this shard only*.

The shard node is intentionally **dumb**:

- No global knowledge of other nodes.
- No query planning.
- Just “execute local queries against my SQLite file”.

All the “smart” behavior lives in the coordinator.

---

### 4.7 Coordinator internals – `coordinator_app.py`

This is where your **custom DBMS** lives.

Key responsibilities:

1. **Routing and replication:**
   - When a new order is created:
     - Insert into baseline Postgres.
     - Compute shard index from `id`.
     - Forward the insert to the correct node’s `/internal/orders` endpoint.
   - Updates and deletes are replicated to both baseline and the correct shard.

2. **Public CRUD API:**
   - `POST /api/orders` – create new order, auto-assign `id` and creation time.
   - `GET /api/orders/{id}` – read (using the node that should hold that id).
   - `PUT /api/orders/{id}` – update (coordinator writes to baseline + shard).
   - `DELETE /api/orders/{id}` – delete on both.

3. **Sample data generation:**
   - `POST /api/generate-sample-data?rows=N`  
     Generates `N` synthetic orders with random:
     - customers (Ada, Turing, Hopper, …),
     - products (Distributed DB Course, Query Optimizer Pro, …),
     - values,
     - statuses.

4. **CSV ingestion:**
   - `POST /api/upload-csv`  
     Accepts a CSV file with columns:
     - `customer_name`
     - `product`
     - `total_value`
     - `status`
   - For each row:
     - Creates an `Order` in baseline DB.
     - Replicates to the correct shard based on `id` assigned.

5. **SQL query interface:**
   - `POST /api/sql/query` with body:
     ```json
     { "sql": "...", "mode": "distributed" | "baseline" }
     ```
   - Hands the SQL string to the **mini SQL engine** (`sql_engine.py`):

     - In **distributed** mode:
       - The coordinator fans out / routes to nodes and merges results.
     - In **baseline** mode:
       - Coordinator executes equivalent SQL directly on Postgres.

6. **Benchmark endpoint:**
   - `GET /api/sql/benchmark`
   - Ensures there are enough rows (generates sample data if needed).
   - Runs a small suite of queries in both modes and measures time:

     1. `SELECT * FROM orders WHERE id = 42;`
     2. `SELECT * FROM orders WHERE total_value > 500;`
     3. Aggregated revenue per product for `status = 'SHIPPED'`.

   - Returns an array of `BenchmarkResult` with fields:
     - `sql`
     - `distributed_ms`
     - `baseline_ms`
     - `speedup` (baseline / distributed).

---

### 4.8 Mini SQL engine – `sql_engine.py`

This file implements a **very small SQL parser** and classifier, not a full SQL engine.

Supported patterns:

1. `SELECT * FROM orders WHERE id = 42;`
   - Recognized via regular expression.
   - Parsed as: kind = `"by_id"`, `id_value = 42`.

2. `SELECT * FROM orders WHERE total_value > 500;`
   - Parsed as: kind = `"high_value"`, `min_total_value = 500.0`.

3. ```sql
   SELECT product, SUM(total_value) as total_revenue
   FROM orders
   WHERE status = 'SHIPPED'
   GROUP BY product;
   ```
   - Parsed as: kind = `"revenue_by_product"`, `status = 'SHIPPED'`.

The coordinator uses this parsed structure to:

- Decide which nodes to call.
- Choose between **single-node lookup** vs **fan-out**.
- Decide whether to locally merge partial aggregates.

This is the exact place where you can say:

> “I implemented a small custom SQL engine that parses a restricted query language and chooses different distributed execution strategies (single-shard vs scatter-gather with aggregate merge).”

---

### 4.9 Front-end – `static/index.html`

A simple HTML + JS page that:

- Provides buttons to:
  - Generate `N` sample orders.
  - Run benchmark.
  - Upload CSV.
- Provides a **SQL playground** text area.
- Shows results in a `<pre>` block as pretty-printed JSON.

This is enough to demonstrate the project live without writing a separate front-end framework.

---

## 5. How to run the software

### 5.1 Prerequisites

- **Docker** and **Docker Compose** installed.
  - On macOS / M‑series: install **Docker Desktop**.
  - On Windows: Docker Desktop + WSL2 is recommended.
  - On Linux: Docker Engine + Compose plugin.

### 5.2 One-command startup

From the project root:

```bash
chmod +x setup.sh
./setup.sh
```

This will:

- Build the `backend` image.
- Start:
  - `coordinator`
  - `node1`, `node2`, `node3`
  - `baseline` (Postgres)

Once it’s up, open:

- **UI:** `http://localhost:8000`  
- **Interactive docs (Swagger):** `http://localhost:8000/docs`

### 5.3 Using the pre-loaded synthetic data

1. Open `http://localhost:8000` in your browser.
2. Click **“Generate 1000 Sample Orders”**.
   - Behind the scenes calls `POST /api/generate-sample-data?rows=1000`.
   - Orders are inserted into baseline DB and replicated to shards.

3. Verify via SQL playground:

   - Example 1 – distributed high-value query:

     ```sql
     SELECT * FROM orders WHERE total_value > 500;
     ```

   - Example 2 – baseline version:

     - Change mode to *baseline* in the dropdown on the page.
     - Run the same SQL to compare result shape and timing.

### 5.4 Using custom CSV data (e.g. from Kaggle)

1. Prepare a CSV with columns:  
   `customer_name, product, total_value, status`

   Example row:

   ```csv
   customer_name,product,total_value,status
   Alice,Distributed DB Course,199.99,SHIPPED
   ```

2. On the UI:
   - Use the **“Upload CSV to Cluster”** section.
   - Choose your CSV file.
   - Click the upload button.

   This triggers `POST /api/upload-csv`:

   - The coordinator reads each row.
   - Inserts into baseline DB and shards.

3. Now you can run SQL against your own data in the playground, e.g.:

   ```sql
   SELECT product, SUM(total_value) as total_revenue
   FROM orders
   WHERE status = 'SHIPPED'
   GROUP BY product;
   ```

4. For more control, you can also use curl:

   ```bash
   curl -X POST http://localhost:8000/api/upload-csv \
     -F "file=@your_dataset.csv"
   ```

---

## 6. Running and interpreting benchmarks

### 6.1 How to run the benchmark

From the UI:

- Click **“Run Benchmark”** – it calls `GET /api/sql/benchmark`.

From the command line:

```bash
curl http://localhost:8000/api/sql/benchmark
```

If not enough data exists, the coordinator auto-generates some orders.

### 6.2 What the benchmark does

For each of these queries:

1. **Point lookup**

   ```sql
   SELECT * FROM orders WHERE id = 42;
   ```

2. **High-value full scan**

   ```sql
   SELECT * FROM orders WHERE total_value > 500;
   ```

3. **Aggregate by product**

   ```sql
   SELECT product, SUM(total_value) as total_revenue
   FROM orders
   WHERE status = 'SHIPPED'
   GROUP BY product;
   ```

The coordinator measures:

- `distributed_ms` – execution time over the sharded nodes.
- `baseline_ms` – execution time over the single Postgres DB.
- `speedup = baseline_ms / distributed_ms` when possible.

Example JSON (your values will differ):

```json
{
  "results": [
    {
      "sql": "SELECT * FROM orders WHERE id = 42;",
      "distributed_ms": 3.2,
      "baseline_ms": 5.1,
      "speedup": 1.59
    },
    {
      "sql": "SELECT * FROM orders WHERE total_value > 500;",
      "distributed_ms": 40.0,
      "baseline_ms": 60.0,
      "speedup": 1.50
    },
    {
      "sql": "SELECT product, SUM(total_value) as total_revenue FROM orders WHERE status = 'SHIPPED' GROUP BY product;",
      "distributed_ms": 25.0,
      "baseline_ms": 35.0,
      "speedup": 1.40
    }
  ]
}
```

### 6.3 How to talk about the results

You can say:

- For **point lookups**, the distributed engine uses shard pruning (`WHERE id = N`) to route queries to a **single node**, often reducing latency versus hitting a large monolithic table.
- For **filter scans** and **aggregates**, the distributed engine can process data **in parallel** on multiple nodes and then merge results, which can outperform a single-node baseline for sufficiently large data or heavy CPU work.
- For small datasets, the baseline may still be faster because it avoids network overhead – this is normal and an important nuance to mention.

---

## 7. Traditional vs improved system – conceptual comparison

### 7.1 Traditional (baseline only)

- Application sends all queries to a single Postgres instance.
- Pros:
  - Mature optimizer.
  - Strong ACID guarantees.
  - Well-known ecosystem.
- Cons:
  - Scaling requires vertical upgrades (bigger machine).
  - Single choke point for CPU, RAM, and I/O.
  - Harder to exploit parallelism across machines.

### 7.2 Your improved design

- Application talks to **a custom coordinator**.
- Coordinator:
  - Applies **routing logic** based on shard key.
  - Uses **SQL parsing** to pick strategies (single-shard vs scatter-gather).
  - Maintains logical consistency across shards and baseline.
- Shards:
  - Scale horizontally – you can add more nodes and change `NODES` env variable.
  - Make full scans cheaper by splitting work.

**Key improvement talking points:**

1. **Logical vs physical separation**
   - The coordinator exposes **one logical table** over many physical nodes.

2. **Query-aware routing**
   - It inspects SQL to decide where to send queries instead of blindly broadcasting.

3. **Parallelism**
   - Some queries can be answered faster by doing work *in parallel* on multiple shards.

4. **Side-by-side baseline**
   - You can always fall back to baseline Postgres, which acts as a control and safety net.

---

## 8. Possible extensions (for extra credit)

- Add **replication**: multiple replicas per shard for high availability.
- Support more of SQL: `LIMIT`, `ORDER BY`, joins between small tables.
- Add basic **cost-based decisions**:
  - e.g., small table → query baseline only,
  - big table / heavy aggregate → prefer distributed.
- Add a **statistics module** that tracks row counts per shard and estimates selectivity.

---

## 9. Summary you can say in one paragraph

> I implemented a small distributed database system with three shard nodes and one baseline PostgreSQL instance. A Python/FastAPI coordinator acts as a custom DBMS: it ingests data (from synthetic generators or CSV), shards it across nodes based on the order ID, and exposes a restricted SQL interface. The coordinator parses queries like `WHERE id = N` and routes them to a single shard, or for aggregates it fans out to all shards and merges partial results. The same queries are executed against a single Postgres database, and a benchmark endpoint compares performance between the traditional single-node setup and the distributed cluster. The whole system is dockerized and can be started with a single script, and I’ve documented the architecture, code, and metrics as a study-style report and slides.

---

*End of study guide.*
