async function loadHealth() {
  const pill = document.getElementById("health-pill");
  if (!pill) return;
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    const s = data.stats;
    pill.textContent = `${s.documents} docs · ${s.pages} pages · ${s.graph_nodes} KG nodes · ${s.hippo_nodes || 0} PPR nodes · ${s.visual_regions} visuals`;
  } catch (err) {
    pill.textContent = "API Offline";
  }
}

function renderBar(label, value, maxVal, unit = "") {
  const pct = maxVal > 0 ? Math.min(100, (value / maxVal) * 100) : 0;
  return `
    <div class="bar-row">
      <span class="bar-label">${label}</span>
      <div class="bar-track"><div class="bar-fill" style="width:${pct.toFixed(1)}%"></div></div>
      <span class="bar-val">${value}${unit}</span>
    </div>
  `;
}

function renderQueryResponse(data) {
  const answerBox = document.getElementById("answer-box");
  answerBox.textContent = data.answer;
  const badge = document.getElementById("verification-badge");
  if (badge && data.verification) {
    if (data.abstained) {
      badge.textContent = "Abstained (Out-of-Domain)";
    } else {
      badge.textContent = `Verified ${data.verification.verified_citations}/${data.verification.total_citations} (${(data.verification.grounding_score * 100).toFixed(0)}%)`;
    }
  }

  const citesEl = document.getElementById("citations-list");
  citesEl.innerHTML = data.citations
    .map((c) => `
      <div class="cite-card">
        <div class="cite-meta">[${c.citation_id}] ${c.doc_id} · p.${c.page_number} · (${c.strategy})</div>
        <div>${c.section_breadcrumb || ""}</div>
        <div style="color:#94a3b8;margin-top:4px;">${c.excerpt}</div>
      </div>
    `)
    .join("");

  const routingEl = document.getElementById("routing-box");
  const w = data.routing.weights;
  routingEl.innerHTML =
    `<div><strong>Intent:</strong> <code>${data.routing.query_intent}</code> ${data.cache_hit ? "<span class='pill'>cache hit</span>" : ""}</div>` +
    renderBar("Tree", (w.tree || 0).toFixed(2), 1) +
    renderBar("Graph", (w.graph || 0).toFixed(2), 1) +
    renderBar("HippoRAG", (w.hippo || 0).toFixed(2), 1) +
    renderBar("Visual", (w.visual || 0).toFixed(2), 1) +
    (w.baseline ? renderBar("Baseline", w.baseline.toFixed(2), 1) : "") +
    `<div style="font-size:0.8rem;color:#94a3b8;">${(data.routing.reasons || []).join(" ")}</div>`;

  const lat = data.latency;
  const maxLat = Math.max(lat.total_ms, 1);
  document.getElementById("latency-box").innerHTML =
    renderBar("Routing", lat.routing_ms.toFixed(2), maxLat, " ms") +
    renderBar("Tree", lat.tree_ms.toFixed(2), maxLat, " ms") +
    renderBar("Graph", lat.graph_ms.toFixed(2), maxLat, " ms") +
    renderBar("HippoRAG", (lat.hippo_ms || 0).toFixed(2), maxLat, " ms") +
    renderBar("Visual", lat.visual_ms.toFixed(2), maxLat, " ms") +
    renderBar("Fusion+Synth", (lat.fusion_ms + lat.synthesis_ms).toFixed(2), maxLat, " ms") +
    renderBar("Total", lat.total_ms.toFixed(2), maxLat, " ms");

  document.getElementById("tree-paths").innerHTML =
    (data.tree_paths || []).map((p) => `<li>${p}</li>`).join("") || "<li>No tree paths</li>";

  document.getElementById("graph-paths").innerHTML =
    (data.graph_paths || []).map((gp) => `<li><code>${gp.join(" ")}</code></li>`).join("") || "<li>No graph paths</li>";

  document.getElementById("hippo-paths").innerHTML =
    (data.hippo_paths || []).map((hp) => `<li><code>${hp.join(" ")}</code></li>`).join("") || "<li>No PPR trails</li>";

  document.getElementById("visual-hits").innerHTML =
    (data.visual_hits || [])
      .map((vh) => `
        <div class="vis-card">
          <div><strong>${vh.region_id}</strong> (${vh.region_type}) · p.${vh.page_number} · score ${vh.score}</div>
          <div style="color:#94a3b8;">bbox: [${(vh.bbox || []).join(", ")}]</div>
          ${vh.image_url ? `<img src="${vh.image_url}" alt="Page ${vh.page_number} visual region" />` : ""}
        </div>
      `)
      .join("") || "<div style='color:#94a3b8;'>No visual hits</div>";

  refreshHistory();
}

async function runQuery() {
  const query = document.getElementById("query-input").value.trim();
  const strategy = document.getElementById("strategy-select").value;
  const collectionEl = document.getElementById("collection-select");
  const collection = collectionEl ? collectionEl.value : "";
  const streamMode = document.getElementById("stream-toggle")?.checked;
  if (!query) return;

  const answerBox = document.getElementById("answer-box");
  answerBox.textContent = "Retrieving and fusing 4-paradigm evidence…";

  if (streamMode) {
    const params = new URLSearchParams({ query, strategy, top_k: "5" });
    if (collection) params.set("collection", collection);
    const es = new EventSource(`/api/query/stream?${params.toString()}`);
    const stages = [];
    es.addEventListener("routing", (e) => {
      const p = JSON.parse(e.data);
      stages.push(`routing (${p.routing.query_intent}, ${p.routing_ms}ms)`);
      answerBox.textContent = stages.join(" -> ");
    });
    es.addEventListener("adapter", (e) => {
      const p = JSON.parse(e.data);
      stages.push(`${p.strategy}: ${p.hit_count} hits (${p.latency_ms}ms)`);
      answerBox.textContent = stages.join(" -> ");
    });
    es.addEventListener("done", (e) => {
      es.close();
      renderQueryResponse(JSON.parse(e.data));
    });
    es.onerror = () => {
      es.close();
    };
    return;
  }

  const bodyPayload = { query, strategy, top_k: 5 };
  if (collection) bodyPayload.collection = collection;

  const res = await fetch("/api/query", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(bodyPayload),
  });
  const data = await res.json();
  if (!res.ok) {
    answerBox.textContent = data.error || "Query failed";
    return;
  }
  renderQueryResponse(data);
}

async function refreshHistory() {
  const histEl = document.getElementById("history-list");
  if (!histEl) return;
  const res = await fetch("/api/history?limit=8");
  const data = await res.json();
  histEl.innerHTML = (data.history || [])
    .map((h) => `<li><a href="/traces/${h.id}/" class="brand-link"><code>[${h.query_intent}]</code> ${h.query.slice(0, 72)}</a> <span class="muted">(${h.total_ms.toFixed(2)} ms)</span></li>`)
    .join("");
}

async function uploadDocument() {
  const input = document.getElementById("upload-file");
  const colInput = document.getElementById("upload-collection");
  const statusEl = document.getElementById("upload-status");
  if (!input.files.length) return;
  const form = new FormData();
  form.append("file", input.files[0]);
  if (colInput && colInput.value.trim()) {
    form.append("collection", colInput.value.trim());
  }
  statusEl.textContent = "Ingesting & syncing ORM…";
  const res = await fetch("/api/ingest/upload", { method: "POST", body: form });
  const data = await res.json();
  if (res.ok) {
    statusEl.textContent = `Indexed: ${data.ingested.map((d) => d.doc_id).join(", ")}`;
    loadHealth();
  } else {
    statusEl.textContent = data.error || "Upload failed";
  }
}

async function loadEvalSummary(rerun = false) {
  const el = document.getElementById("eval-summary");
  if (!el) return;
  el.textContent = rerun ? "Running benchmark suite…" : "Loading evaluation summary…";
  const res = await fetch(`/api/eval/summary?run=${rerun}`);
  const data = await res.json();
  const b = data.overall.baseline;
  const h = data.overall.hybrid;
  el.innerHTML = `
    <table>
      <thead>
        <tr>
          <th>Metric (${b.query_count} queries)</th>
          <th>Baseline</th>
          <th>Hybrid (4-Paradigm)</th>
          <th>Delta</th>
        </tr>
      </thead>
      <tbody>
        <tr><td>Hit@${data.top_k}</td><td>${b.hit_at_k.toFixed(3)}</td><td>${h.hit_at_k.toFixed(3)}</td><td>${(h.hit_at_k - b.hit_at_k).toFixed(3)}</td></tr>
        <tr><td>Recall@${data.top_k}</td><td>${b.recall_at_k.toFixed(3)}</td><td>${h.recall_at_k.toFixed(3)}</td><td>${(h.recall_at_k - b.recall_at_k).toFixed(3)}</td></tr>
        <tr><td>Fact Coverage</td><td>${b.fact_coverage.toFixed(3)}</td><td>${h.fact_coverage.toFixed(3)}</td><td>+${(h.fact_coverage - b.fact_coverage).toFixed(3)}</td></tr>
        <tr><td>Citation Accuracy</td><td>${b.citation_accuracy.toFixed(3)}</td><td>${h.citation_accuracy.toFixed(3)}</td><td>+${(h.citation_accuracy - b.citation_accuracy).toFixed(3)}</td></tr>
        <tr><td>p50 Latency (ms)</td><td>${b.p50_latency_ms.toFixed(2)}</td><td>${h.p50_latency_ms.toFixed(2)}</td><td>+${(h.p50_latency_ms - b.p50_latency_ms).toFixed(2)}</td></tr>
        <tr><td>p95 Latency (ms)</td><td>${b.p95_latency_ms.toFixed(2)}</td><td>${h.p95_latency_ms.toFixed(2)}</td><td>+${(h.p95_latency_ms - b.p95_latency_ms).toFixed(2)}</td></tr>
      </tbody>
    </table>
  `;
}

document.getElementById("run-btn")?.addEventListener("click", runQuery);
document.getElementById("query-input")?.addEventListener("keydown", (e) => {
  if (e.key === "Enter") runQuery();
});
document.querySelectorAll(".preset").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.getElementById("query-input").value = btn.dataset.q;
    runQuery();
  });
});
document.getElementById("upload-btn")?.addEventListener("click", uploadDocument);
document.getElementById("refresh-eval-btn")?.addEventListener("click", () => loadEvalSummary(true));

loadHealth();
loadEvalSummary(false);
