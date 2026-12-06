/* Bounded Hackathon Assistant — Workbench Client */

const state = {
  presets: [],
  projects: [],
  toolsLoaded: false,
  guides: [],
};

const el = (id) => document.getElementById(id);

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderMarkdownSafe(mdText, citations) {
  const citationSet = new Set((citations || []).map((c) => c.citation_id));
  const lines = String(mdText || "").split("\n");
  const out = [];
  let inList = false;

  const formatInline = (raw) => {
    let s = escapeHtml(raw);
    // Bold **text**
    s = s.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    // Italic *text*
    s = s.replace(/\*(.+?)\*/g, "<em>$1</em>");
    // Inline citations inside backticks `[id]` or plain [id]
    s = s.replace(/`\[([^\]]+)\]`|\[([^\]]+)\]/g, (full, g1, g2) => {
      const cid = g1 || g2;
      if (citationSet.has(cid)) {
        return `<button type="button" class="cite-link" data-cite="${escapeHtml(cid)}">[${escapeHtml(cid)}]</button>`;
      }
      return `<code>${escapeHtml(cid)}</code>`;
    });
    // Remaining `code`
    s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
    return s;
  };

  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed) {
      if (inList) {
        out.push("</ul>");
        inList = false;
      }
      continue;
    }

    if (trimmed.startsWith("#### ")) {
      if (inList) {
        out.push("</ul>");
        inList = false;
      }
      out.push(`<h4>${formatInline(trimmed.slice(5))}</h4>`);
    } else if (trimmed.startsWith("### ")) {
      if (inList) {
        out.push("</ul>");
        inList = false;
      }
      out.push(`<h3>${formatInline(trimmed.slice(4))}</h3>`);
    } else if (trimmed.startsWith("> ")) {
      if (inList) {
        out.push("</ul>");
        inList = false;
      }
      out.push(`<blockquote>${formatInline(trimmed.slice(2))}</blockquote>`);
    } else if (trimmed.startsWith("- ") || /^\d+\.\s+/.test(trimmed)) {
      if (!inList) {
        out.push("<ul>");
        inList = true;
      }
      const itemText = trimmed.startsWith("- ")
        ? trimmed.slice(2)
        : trimmed.replace(/^\d+\.\s+/, "");
      out.push(`<li>${formatInline(itemText)}</li>`);
    } else {
      if (inList) {
        out.push("</ul>");
        inList = false;
      }
      out.push(`<p>${formatInline(trimmed)}</p>`);
    }
  }
  if (inList) out.push("</ul>");
  return out.join("\n");
}

function updateMeter(barId, textId, used, max) {
  const pct = max > 0 ? Math.min(100, Math.round((used / max) * 100)) : 0;
  const bar = el(barId);
  bar.style.width = `${pct}%`;
  bar.classList.remove("warn", "err");
  if (pct >= 100) bar.classList.add("err");
  else if (pct >= 75) bar.classList.add("warn");
  el(textId).textContent = `${used} / ${max}`;
}

function highlightCitation(citationId) {
  const cards = document.querySelectorAll(".citation-card");
  cards.forEach((card) => {
    const match = card.dataset.citationId === citationId;
    card.classList.toggle("highlighted", match);
    if (match) {
      card.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  });
}

function renderRunResult(result) {
  const { usage, stop_reason, stop_detail, citations, trace, answer, run_id } = result;

  el("run-id-badge").textContent = `run: ${run_id}`;
  el("run-meta").textContent = `${usage.engine_mode} · ${usage.model_name} · ${usage.duration_ms} ms`;

  // Stop banner
  const banner = el("stop-banner");
  banner.classList.remove("hidden", "ok", "warn", "err");
  if (stop_reason === "completed") {
    banner.classList.add("ok");
  } else if (stop_reason === "max_steps_reached" || stop_reason === "max_tokens_reached" || stop_reason === "max_tool_calls_reached") {
    banner.classList.add("warn");
  } else {
    banner.classList.add("err");
  }
  banner.innerHTML = `<strong>Stop Reason:</strong> <code>${escapeHtml(stop_reason)}</code> — ${escapeHtml(stop_detail)}`;

  // Answer
  const answerEl = el("answer-body");
  answerEl.classList.remove("empty-state");
  answerEl.innerHTML = renderMarkdownSafe(answer, citations);
  answerEl.querySelectorAll(".cite-link").forEach((btn) => {
    btn.addEventListener("click", () => highlightCitation(btn.dataset.cite));
  });

  // Citations
  const citSec = el("citations-section");
  const citList = el("citations-list");
  el("citations-count").textContent = String(citations.length);
  if (citations.length > 0) {
    citSec.classList.remove("hidden");
    citList.innerHTML = citations
      .map(
        (c) => `
        <div class="citation-card" data-citation-id="${escapeHtml(c.citation_id)}">
          <div class="citation-head">
            <span class="citation-id">[${escapeHtml(c.citation_id)}]</span>
            <span class="citation-locator">${escapeHtml(c.source_type)} · ${escapeHtml(c.locator)}</span>
          </div>
          <div><strong>${escapeHtml(c.title)}</strong> <span class="meta-text">(via ${escapeHtml(c.tool_name)})</span></div>
          <p class="citation-excerpt">${escapeHtml(c.excerpt)}</p>
        </div>`
      )
      .join("");
  } else {
    citSec.classList.add("hidden");
    citList.innerHTML = "";
  }

  // Meters
  updateMeter("meter-steps-bar", "meter-steps-text", usage.steps_used, usage.max_steps);
  updateMeter("meter-tokens-bar", "meter-tokens-text", usage.tokens_used, usage.max_tokens);
  updateMeter("meter-tools-bar", "meter-tools-text", usage.tool_calls_used, usage.max_tool_calls);
  el("stat-stop").textContent = stop_reason;
  el("stat-dups").textContent = String(usage.duplicate_calls_blocked);
  el("stat-latency").textContent = `${usage.duration_ms} ms`;

  // Trace list
  const traceEl = el("trace-list");
  traceEl.classList.remove("empty-state");
  el("trace-count").textContent = `${trace.length} step(s)`;
  traceEl.innerHTML = trace
    .map((step) => {
      const argsJson = JSON.stringify(step.arguments || {}, null, 2);
      const rawJson = step.raw_result ? JSON.stringify(step.raw_result, null, 2) : null;
      const toolLabel = step.tool_name ? `<code>${escapeHtml(step.tool_name)}</code>` : escapeHtml(step.phase);
      return `
        <div class="trace-item status-${escapeHtml(step.status)}">
          <div class="trace-head">
            <div class="trace-title">
              <span class="mono">#${step.step_index}</span>
              <span>${toolLabel}</span>
            </div>
            <span class="status-badge ${escapeHtml(step.status)}">${escapeHtml(step.status)}</span>
          </div>
          <p class="trace-summary">${escapeHtml(step.summary)}</p>
          <div class="trace-meta">
            <span>phase: ${escapeHtml(step.phase)}</span>
            <span>tokens: ${step.cumulative_tokens}</span>
            <span>${step.duration_ms} ms</span>
          </div>
          <details class="trace-details">
            <summary>Inspect payload${rawJson ? " & MCP output" : ""}</summary>
            ${Object.keys(step.arguments || {}).length ? `<pre>// arguments\n${escapeHtml(argsJson)}</pre>` : ""}
            ${rawJson ? `<pre>// mcp_result\n${escapeHtml(rawJson)}</pre>` : ""}
          </details>
        </div>`;
    })
    .join("");
}

async function fetchJson(url, options) {
  const resp = await fetch(url, options);
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }));
    throw new Error(err.detail || `HTTP ${resp.status}`);
  }
  return resp.json();
}

async function init() {
  try {
    const [health, projects, presets, kb] = await Promise.all([
      fetchJson("/api/health"),
      fetchJson("/api/projects"),
      fetchJson("/api/presets"),
      fetchJson("/api/kb"),
    ]);

    el("engine-pill").textContent = `Engine: ${health.engine_mode} (${health.model_name})`;
    el("mcp-pill").textContent = `MCP ${health.mcp_transport} · ${health.guides_count} guides · ${health.projects_count} projects`;

    state.projects = projects;
    el("project-select").innerHTML = projects
      .map(
        (p) =>
          `<option value="${escapeHtml(p.project_id)}">${escapeHtml(p.name)} (${p.checklist_done}/${p.checklist_total} tasks)</option>`
      )
      .join("");

    state.presets = presets;
    el("presets-list").innerHTML = presets
      .map(
        (pr) => `
        <button type="button" class="preset-chip" data-preset-id="${escapeHtml(pr.id)}">
          <span class="preset-tag">${escapeHtml(pr.category)}</span>
          <span>${escapeHtml(pr.label)}</span>
        </button>`
      )
      .join("");

    document.querySelectorAll(".preset-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        const preset = state.presets.find((p) => p.id === btn.dataset.presetId);
        if (!preset) return;
        el("project-select").value = preset.project_id;
        el("prompt-input").value = preset.prompt;
        el("max-steps").value = preset.budgets.max_steps;
        el("max-tokens").value = preset.budgets.max_tokens;
        el("max-tools").value = preset.budgets.max_tool_calls;
        el("timeout-sec").value = preset.budgets.timeout_seconds;
        el("dup-guard").checked = preset.budgets.duplicate_call_guard;
        el("sim-dup").checked = Boolean(preset.simulate_duplicate_loop);
        runPrompt();
      });
    });

    // Load KB explorer select
    state.guides = kb.guides || [];
    const docSelect = el("kb-doc-select");
    docSelect.innerHTML = state.guides
      .map((g) => `<option value="${escapeHtml(g.doc_id)}">${escapeHtml(g.title)} (${escapeHtml(g.doc_id)})</option>`)
      .join("");
    docSelect.addEventListener("change", () => loadDoc(docSelect.value));
    if (state.guides.length > 0) {
      loadDoc(state.guides[0].doc_id);
    }

    // Default first prompt text in box without auto-submitting
    if (presets.length > 0) {
      el("prompt-input").value = presets[0].prompt;
    }
  } catch (err) {
    el("mcp-pill").classList.remove("pill-ok");
    el("mcp-pill").classList.add("pill-err");
    el("mcp-pill").textContent = `Init error: ${err.message}`;
  }
}

async function loadDoc(docId) {
  const viewer = el("kb-doc-viewer");
  viewer.textContent = "Loading…";
  try {
    const doc = await fetchJson(`/api/kb/${encodeURIComponent(docId)}`);
    viewer.textContent = doc.content;
  } catch (err) {
    viewer.textContent = `Failed to load document: ${err.message}`;
  }
}

async function loadMcpTools() {
  const container = el("mcp-tools-list");
  container.textContent = "Querying MCP server over stdio…";
  try {
    const tools = await fetchJson("/api/mcp/tools");
    state.toolsLoaded = true;
    container.innerHTML = tools
      .map(
        (t) => `
        <div class="tool-card">
          <h3>${escapeHtml(t.name)}</h3>
          <p>${escapeHtml(t.description)}</p>
          <pre>${escapeHtml(JSON.stringify(t.input_schema, null, 2))}</pre>
        </div>`
      )
      .join("");
  } catch (err) {
    container.textContent = `Failed to list MCP tools: ${err.message}`;
  }
}

async function runPrompt() {
  const btn = el("run-btn");
  const prompt = el("prompt-input").value.trim();
  if (!prompt) return;

  btn.disabled = true;
  btn.textContent = "Running MCP Agent…";
  el("run-meta").textContent = "Executing bounded MCP loop…";

  try {
    const payload = {
      prompt,
      project_id: el("project-select").value || "pulse-ai",
      simulate_duplicate_loop: el("sim-dup").checked,
      budgets: {
        max_steps: Number(el("max-steps").value) || 6,
        max_tokens: Number(el("max-tokens").value) || 4000,
        max_tool_calls: Number(el("max-tools").value) || 8,
        timeout_seconds: Number(el("timeout-sec").value) || 25,
        duplicate_call_guard: el("dup-guard").checked,
        require_citations: true,
      },
    };
    const result = await fetchJson("/api/agent/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    renderRunResult(result);
  } catch (err) {
    const banner = el("stop-banner");
    banner.classList.remove("hidden", "ok", "warn");
    banner.classList.add("err");
    banner.textContent = `Request error: ${err.message}`;
  } finally {
    btn.disabled = false;
    btn.textContent = "Run Bounded Agent";
  }
}

document.getElementById("agent-form").addEventListener("submit", (e) => {
  e.preventDefault();
  runPrompt();
});

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    const target = btn.dataset.tab;
    document.querySelectorAll(".tab-btn").forEach((b) => {
      const active = b === btn;
      b.classList.toggle("active", active);
      b.setAttribute("aria-pressed", String(active));
    });
    el("tab-workbench").classList.toggle("hidden", target !== "workbench");
    el("tab-explorer").classList.toggle("hidden", target !== "explorer");
    if (target === "explorer" && !state.toolsLoaded) {
      loadMcpTools();
    }
  });
});

el("refresh-tools-btn").addEventListener("click", loadMcpTools);

init();
