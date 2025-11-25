async function apiGet(path) {
  const res = await fetch(path);
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || ("HTTP " + res.status));
  }
  return res.json();
}

async function apiPost(path, body) {
  const res = await fetch(path, {
    method: "POST",
    headers: body instanceof FormData ? undefined : { "Content-Type": "application/json" },
    body: body instanceof FormData ? body : JSON.stringify(body || {})
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || ("HTTP " + res.status));
  }
  return res.json();
}

function renderJSON(elementId, obj) {
  const el = document.getElementById(elementId);
  el.textContent = JSON.stringify(obj, null, 2);
}

async function loadDatasetInfo() {
  const el = document.getElementById("dataset-info");
  try {
    const info = await apiGet("/dataset");
    el.innerHTML = `
      <div><span class="pill">table</span> <code>${info.table_name}</code></div>
      <div><span class="pill">columns</span> ${info.columns.join(", ")}</div>
      <div><span class="pill">partition</span> <code>${info.partition_column}</code></div>
      <div><span class="pill">rows</span> ~${info.row_count_estimate}</div>
    `;
  } catch (e) {
    el.textContent = "No dataset loaded yet.";
  }
}

async function handleUpload(evt) {
  evt.preventDefault();
  const fileInput = document.getElementById("csv-file");
  const statusEl = document.getElementById("upload-status");
  if (!fileInput.files.length) {
    statusEl.textContent = "Please choose a CSV file first.";
    return;
  }
  const form = new FormData();
  form.append("file", fileInput.files[0]);
  statusEl.textContent = "Uploading and ingesting...";
  try {
    const res = await apiPost("/dataset/upload", form);
    statusEl.textContent = "Ingested table " + res.table_name + " with " + res.columns.length + " columns.";
    await loadDatasetInfo();
  } catch (e) {
    statusEl.textContent = "Upload failed: " + e.message;
  }
}

async function handleLoadSample() {
  const statusEl = document.getElementById("upload-status");
  statusEl.textContent = "Loading sample dataset...";
  try {
    const res = await apiPost("/dataset/load-sample", {});
    statusEl.textContent = "Sample dataset loaded as table " + res.table_name + ".";
    await loadDatasetInfo();
  } catch (e) {
    statusEl.textContent = "Sample load failed: " + e.message;
  }
}

async function handleCreateRow(evt) {
  evt.preventDefault();
  const txt = document.getElementById("create-row-json").value.trim();
  const outId = "create-row-result";
  if (!txt) {
    renderJSON(outId, { error: "Provide a JSON object for non-id columns." });
    return;
  }
  try {
    const data = JSON.parse(txt);
    const res = await apiPost("/rows", { data });
    renderJSON(outId, res);
  } catch (e) {
    renderJSON(outId, { error: e.message });
  }
}

async function loadRows() {
  const container = document.getElementById("rows-table");
  container.textContent = "Loading...";
  try {
    const res = await apiGet("/rows?limit=20");
    const cols = res.columns;
    const rows = res.rows;

    if (!rows.length) {
      container.textContent = "No rows.";
      return;
    }

    let html = "<table><thead><tr>";
    for (const c of cols) {
      html += "<th>" + c + "</th>";
    }
    html += "</tr></thead><tbody>";
    for (const r of rows) {
      html += "<tr>";
      for (const v of r) {
        html += "<td>" + (v === null ? "" : v) + "</td>";
      }
      html += "</tr>";
    }
    html += "</tbody></table>";
    container.innerHTML = html;
  } catch (e) {
    container.textContent = "Failed to load rows: " + e.message;
  }
}

async function runQuery() {
  const sql = document.getElementById("sql-input").value.trim();
  const mode = document.getElementById("sql-mode").value;
  const outId = "query-result";
  if (!sql) {
    renderJSON(outId, { error: "Provide a SQL query." });
    return;
  }
  try {
    const res = await apiPost("/query/execute", { sql, mode });
    renderJSON(outId, res);
  } catch (e) {
    renderJSON(outId, { error: e.message });
  }
}

async function runFullScanBenchmark() {
  const outId = "benchmark-result";
  renderJSON(outId, { status: "Running full-scan benchmark..." });
  try {
    const res = await apiPost("/benchmark/full-scan?iterations=5", {});
    renderJSON(outId, res);
  } catch (e) {
    renderJSON(outId, { error: e.message });
  }
}

async function runPruningBenchmark() {
  const outId = "benchmark-result";
  renderJSON(outId, { status: "Running pruning benchmark..." });
  try {
    const res = await apiPost("/benchmark/pruning?iterations=5", {});
    renderJSON(outId, res);
  } catch (e) {
    renderJSON(outId, { error: e.message });
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("upload-form").addEventListener("submit", handleUpload);
  document.getElementById("load-sample-btn").addEventListener("click", handleLoadSample);
  document.getElementById("create-row-form").addEventListener("submit", handleCreateRow);
  document.getElementById("load-rows-btn").addEventListener("click", loadRows);
  document.getElementById("run-query-btn").addEventListener("click", runQuery);
  document.getElementById("full-scan-bench-btn").addEventListener("click", runFullScanBenchmark);
  document.getElementById("pruning-bench-btn").addEventListener("click", runPruningBenchmark);
  document.getElementById("refresh-dataset-btn").addEventListener("click", loadDatasetInfo);
  loadDatasetInfo();
});
