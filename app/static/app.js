// Dashboard logic. All rendering escapes text; no credentials ever live here.
(function () {
  const $ = (s) => document.querySelector(s);
  const state = { status: null, list: [], current: null, data: null };
  let accessToken = sessionStorage.getItem("osint_token") || "";

  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  function safeUrl(u) { return /^https?:\/\//i.test(u || "") ? u : ""; }

  async function api(path, opts = {}) {
    const headers = { "Content-Type": "application/json", ...(accessToken ? { "X-Access-Token": accessToken } : {}) };
    const res = await fetch(path, { ...opts, headers: { ...headers, ...(opts.headers || {}) } });
    if (res.status === 401) {
      accessToken = prompt("Access token (APP_ACCESS_TOKEN):") || "";
      sessionStorage.setItem("osint_token", accessToken);
      return api(path, opts);
    }
    const ct = res.headers.get("content-type") || "";
    const body = ct.includes("json") ? await res.json() : await res.text();
    if (!res.ok) throw new Error((body && body.detail) ? (typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail)) : `HTTP ${res.status}`);
    return body;
  }

  // Minimal, safe markdown: escape first, then format.
  function md(text) {
    let h = esc(text);
    h = h.replace(/^### (.*)$/gm, "<h3>$1</h3>").replace(/^## (.*)$/gm, "<h2>$1</h2>").replace(/^# (.*)$/gm, "<h2>$1</h2>");
    h = h.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>");
    h = h.replace(/(^|\n)((?:[-*] .*(?:\n|$))+)/g, (m, p, block) =>
      p + "<ul>" + block.trim().split("\n").map((l) => "<li>" + l.replace(/^[-*] /, "") + "</li>").join("") + "</ul>");
    h = h.replace(/\[F(\d+)( - unverified citation)?\]/g, (m, id, bad) =>
      `<span class="cite${bad ? " bad" : ""}" data-fid="${id}">[F${id}${bad ? " ?" : ""}]</span>`);
    return h.replace(/\n/g, "<br>");
  }

  function confBar(c) {
    const wrap = document.createElement("span"); wrap.className = "bar";
    const i = document.createElement("i");
    i.style.width = Math.round(c * 100) + "%";
    i.style.background = c >= 0.75 ? "var(--ok)" : c >= 0.45 ? "var(--warn)" : "var(--info)";
    wrap.appendChild(i); return wrap;
  }

  // ---------- status ----------
  async function loadStatus() {
    state.status = await api("/api/status");
    const s = $("#llm-status");
    if (state.status.llm.configured) {
      s.textContent = `Model: ${state.status.llm.model} · checking…`;
      api("/api/llm/models").then((m) => {
        s.textContent = `Model: ${state.status.llm.model} · ${m.configured_model_available ? "available" : "NOT in /models list"}`;
        s.className = "status " + (m.configured_model_available ? "ok" : "bad");
      }).catch((e) => { s.textContent = `Model: ${state.status.llm.model} · API unreachable: ${e.message}`; s.className = "status bad"; });
    } else { s.textContent = "AI model not configured (set TERA_API_KEY / TERA_MODEL in .env)"; s.className = "status bad"; }
  }

  // ---------- history ----------
  async function loadList() {
    state.list = (await api("/api/investigations")).investigations;
    renderList();
  }
  function renderList() {
    const q = $("#history-filter").value.toLowerCase();
    const ul = $("#history"); ul.innerHTML = "";
    state.list.filter((i) => i.title.toLowerCase().includes(q)).forEach((i) => {
      const li = document.createElement("li");
      if (state.current === i.id) li.className = "active";
      li.innerHTML = `<div class="t">${esc(i.title)}</div><div class="muted">${esc(i.updated_at.slice(0, 16).replace("T", " "))} · ${i.finding_count} findings</div>`;
      li.onclick = () => open(i.id);
      ul.appendChild(li);
    });
  }

  // ---------- investigation ----------
  async function open(id) {
    state.current = id;
    state.data = await api(`/api/investigations/${id}`);
    $("#empty").classList.add("hidden"); $("#workspace").classList.remove("hidden");
    renderAll(); renderList();
  }
  function renderAll() {
    const { investigation: inv, analysis: a } = state.data;
    $("#inv-title").textContent = inv.title;
    $("#inv-meta").textContent = `${state.status.subject_bases[inv.subject_basis]} · ` +
      inv.identifiers.map((i) => `${i.kind}: ${i.value}`).join(", ") + (inv.llm_allowed ? " · AI analysis allowed" : " · AI analysis off");
    $("#summary-btn").disabled = !inv.llm_allowed;
    $("#chat-input").disabled = !inv.llm_allowed;
    $("#chat-input").placeholder = inv.llm_allowed ? "Ask the agent, e.g. “Check my email exposure and summarise what I should fix”" : "AI analysis is disabled for this investigation - use Run all sources and Export.";
    const st = a.stats;
    $("#stats").innerHTML = [["Findings", st.total], ["Verified", st.verified], ["Unverified", st.unverified],
      ["Info", st.info], ["Conflicts", a.conflicts.length], ["Sources", st.sources.length]]
      .map(([k, v]) => `<div class="stat"><span class="muted">${k}</span><b>${v}</b></div>`).join("");
    renderChat(); renderEvidence(); renderSources(); renderConflicts();
    OsintGraph.render($("#graph"), a.graph, focusFinding);
    $("#graph-legend").innerHTML = "";
    Object.entries(OsintGraph.COLORS).forEach(([k, c]) => {
      const s = document.createElement("span"); s.textContent = k; s.style.setProperty("--c", c); $("#graph-legend").appendChild(s);
    });
    const cats = [...new Set(a.findings.map((f) => f.category))].sort();
    const sel = $("#f-cat"), cur = sel.value;
    sel.innerHTML = `<option value="">All categories</option>` + cats.map((c) => `<option>${esc(c)}</option>`).join("");
    sel.value = cats.includes(cur) ? cur : "";
  }

  function renderChat() {
    const box = $("#chat"); box.innerHTML = "";
    const msgs = state.data.messages;
    if (!msgs.length) addMsg("system", "No messages yet. Run sources, or ask the agent to plan and run the investigation.");
    msgs.forEach((m) => addMsg(m.role, m.content));
  }
  function addMsg(role, text, extra) {
    const d = document.createElement("div");
    d.className = "msg " + role; d.dir = "auto";
    d.innerHTML = role === "user" ? esc(text) : md(text);
    if (extra) { const t = document.createElement("div"); t.className = "tools"; t.textContent = extra; d.appendChild(t); }
    $("#chat").appendChild(d); $("#chat").scrollTop = 1e9;
    return d;
  }

  function isNeg(f) { return f.resolved_status === "info" && (f.attributes.exists === false || f.attributes.error); }

  function renderEvidence() {
    const fs = $("#f-status").value, fc = $("#f-cat").value, neg = $("#f-neg").checked;
    const box = $("#evidence"); box.innerHTML = "";
    const rows = state.data.analysis.findings.filter((f) => (!fs || f.resolved_status === fs) && (!fc || f.category === fc) && (neg || !isNeg(f)));
    if (!rows.length) { box.innerHTML = `<div class="muted">No findings match.</div>`; return; }
    rows.forEach((f) => {
      const c = document.createElement("div"); c.className = "card"; c.id = "f-" + f.id;
      const url = safeUrl(f.source_url);
      c.innerHTML = `<div class="row"><span class="muted">F${f.id} · ${esc(f.category)}</span>
        <span><span class="badge ${esc(f.resolved_status)}">${esc(f.resolved_status)}</span> <span class="cb"></span> ${f.confidence.toFixed(2)}</span></div>
        <div class="title" dir="auto">${esc(f.title)}</div>
        ${f.detail ? `<div class="detail" dir="auto">${esc(f.detail)}</div>` : ""}
        ${f.notes.map((n) => `<div class="note">↳ ${esc(n)}</div>`).join("")}
        <div class="src">Source: ${url ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(f.source_name)}</a>` : esc(f.source_name)}
        · query ${esc(f.query_kind)}=${esc(f.query_value)} · retrieved ${esc(f.retrieved_at)}</div>`;
      c.querySelector(".cb").appendChild(confBar(f.confidence));
      box.appendChild(c);
    });
  }

  function renderSources() {
    const { runs, plan } = state.data;
    const connectors = Object.fromEntries(state.status.connectors.map((c) => [c.name, c]));
    let h = `<h4>Planned searches</h4><table><tr><th>Source</th><th>Query</th><th>Sends to</th><th></th></tr>`;
    plan.forEach((p, i) => {
      h += `<tr><td>${esc(connectors[p.connector]?.label || p.connector)}</td><td>${esc(p.kind)}=${esc(p.value)}</td>
        <td class="muted">${esc(p.sends_to)}</td><td>${p.configured ? `<button class="small" data-run="${i}">Run</button>` : `<span class="muted">needs key</span>`}</td></tr>`;
    });
    h += `</table><h4>Source runs</h4><table><tr><th>Source</th><th>Query</th><th>Result</th><th>Time (UTC)</th></tr>`;
    runs.slice().reverse().forEach((r) => {
      h += `<tr><td>${esc(r.connector)}</td><td>${esc(r.query_kind)}=${esc(r.query_value)}</td>
        <td class="${r.ok ? "ok" : "fail"}">${r.ok ? r.finding_count + " findings" : esc(r.error)}</td><td class="muted">${esc(r.ran_at)}</td></tr>`;
    });
    h += `</table>`;
    $("#tab-sources").innerHTML = h;
    $("#tab-sources").querySelectorAll("[data-run]").forEach((b) => b.onclick = async () => {
      const p = plan[+b.dataset.run]; b.disabled = true;
      try { await api(`/api/investigations/${state.current}/run`, { method: "POST", body: JSON.stringify({ connector: p.connector, kind: p.kind, value: p.value }) }); }
      catch (e) { alert(e.message); }
      await open(state.current);
    });
  }

  function renderConflicts() {
    const { conflicts, correlations } = state.data.analysis;
    let h = "<h4>Conflicts</h4>";
    h += conflicts.length ? conflicts.map((c) => `<div class="card"><div class="title">${esc(c.description)}</div>
      <div class="detail">${esc(JSON.stringify(c.values))}</div><div class="src">${c.finding_ids.map((i) => `<span class="cite" data-fid="${i}">F${i}</span>`).join(" ")}</div></div>`).join("")
      : `<div class="muted">No conflicting results detected.</div>`;
    h += "<h4>Correlations</h4>";
    h += correlations.length ? correlations.map((c) => `<div class="card"><div class="title">${esc(c.type.replace(/_/g, " "))}</div>
      <div class="detail">${esc(c.entity || (c.sources || []).join(", "))}</div><div class="src">${c.finding_ids.map((i) => `<span class="cite" data-fid="${i}">F${i}</span>`).join(" ")}</div></div>`).join("")
      : `<div class="muted">No cross-source correlations yet.</div>`;
    $("#tab-conflicts").innerHTML = h;
  }

  function focusFinding(id) {
    switchTab("evidence");
    $("#f-status").value = ""; $("#f-cat").value = ""; $("#f-neg").checked = true; renderEvidence();
    const c = document.getElementById("f-" + id);
    if (c) { c.scrollIntoView({ behavior: "smooth", block: "center" }); c.classList.add("flash"); setTimeout(() => c.classList.remove("flash"), 1500); }
  }

  function switchTab(name) {
    document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
    ["evidence", "sources", "graph", "conflicts"].forEach((t) => $("#tab-" + t).classList.toggle("hidden", t !== name));
  }

  // ---------- new investigation dialog ----------
  function identRow(kind = "email", value = "") {
    const d = document.createElement("div"); d.className = "ident-row";
    d.innerHTML = `<select>${["email", "username", "domain", "phone"].map((k) => `<option ${k === kind ? "selected" : ""}>${k}</option>`).join("")}</select>
      <input placeholder="value (phone in +968… format)" value="${esc(value)}" maxlength="320"><button type="button" class="ghost small">✕</button>`;
    d.querySelector("button").onclick = () => d.remove();
    $("#ident-rows").appendChild(d);
  }
  function openNew() {
    $("#new-form").reset(); $("#new-error").textContent = ""; $("#ident-rows").innerHTML = ""; identRow();
    $("#basis").innerHTML = Object.entries(state.status.subject_bases).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("");
    $("#conn-list").innerHTML = state.status.connectors.map((c) => `<label><input type="checkbox" value="${esc(c.name)}" ${c.configured ? "checked" : ""}>
      <span><b>${esc(c.label)}</b> - ${esc(c.supports.join(", "))} → ${esc(c.sends_identifier_to)} ${c.configured ? "" : "<em>(not configured)</em>"}</span></label>`).join("");
    $("#new-dialog").showModal();
  }
  async function submitNew(ev) {
    ev.preventDefault();
    const f = $("#new-form");
    const body = {
      title: f.title.value, subject_basis: f.subject_basis.value, authorization_note: f.authorization_note.value,
      identifiers: [...document.querySelectorAll(".ident-row")].map((r) => ({ kind: r.querySelector("select").value, value: r.querySelector("input").value.trim() })).filter((i) => i.value),
      allowed_connectors: [...document.querySelectorAll("#conn-list input:checked")].map((i) => i.value),
      llm_allowed: f.llm_allowed.checked, attestation: f.attestation.checked,
    };
    try {
      const r = await api("/api/investigations", { method: "POST", body: JSON.stringify(body) });
      $("#new-dialog").close(); await loadList(); await open(r.id);
    } catch (e) { $("#new-error").textContent = e.message; }
  }

  // ---------- actions ----------
  async function busy(btn, fn) { btn.disabled = true; const t = btn.textContent; btn.textContent = "Working…"; try { await fn(); } catch (e) { alert(e.message); } finally { btn.disabled = false; btn.textContent = t; } }

  function bind() {
    $("#new-btn").onclick = openNew; $("#empty-new").onclick = openNew;
    $("#new-cancel").onclick = () => $("#new-dialog").close();
    $("#add-ident").onclick = () => identRow();
    $("#new-form").addEventListener("submit", submitNew);
    $("#history-filter").oninput = renderList;
    document.querySelectorAll(".tabs button").forEach((b) => b.onclick = () => switchTab(b.dataset.tab));
    ["#f-status", "#f-cat", "#f-neg"].forEach((s) => $(s).onchange = renderEvidence);
    document.body.addEventListener("click", (e) => { const t = e.target.closest(".cite"); if (t) focusFinding(t.dataset.fid); });

    $("#run-all").onclick = () => busy($("#run-all"), async () => {
      const r = await api(`/api/investigations/${state.current}/run`, { method: "POST", body: "{}" });
      const ok = r.results.filter((x) => x.ok).length;
      await open(state.current);
      addMsg("system", `Ran ${r.results.length} source checks: ${ok} succeeded, ${r.results.length - ok} failed (see Sources tab).`);
    });
    $("#summary-btn").onclick = () => busy($("#summary-btn"), async () => {
      await api(`/api/investigations/${state.current}/summary`, { method: "POST" }); await open(state.current);
    });
    $("#export-btn").onclick = async () => {
      const fmt = $("#export-fmt").value;
      const res = await fetch(`/api/investigations/${state.current}/report?format=${fmt}`, { headers: accessToken ? { "X-Access-Token": accessToken } : {} });
      const blob = await res.blob(); const a = document.createElement("a");
      a.href = URL.createObjectURL(blob); a.download = `investigation-${state.current}.${fmt}`; a.click(); URL.revokeObjectURL(a.href);
    };
    $("#delete-btn").onclick = async () => {
      if (!confirm("Permanently delete this investigation and all its findings?")) return;
      await api(`/api/investigations/${state.current}`, { method: "DELETE" });
      state.current = null; $("#workspace").classList.add("hidden"); $("#empty").classList.remove("hidden"); loadList();
    };
    $("#chat-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const input = $("#chat-input"), text = input.value.trim(); if (!text) return;
      input.value = ""; addMsg("user", text); const pending = addMsg("system", "Agent is working…");
      try {
        const r = await api(`/api/investigations/${state.current}/chat`, { method: "POST", body: JSON.stringify({ message: text }) });
        pending.remove();
        state.data = await api(`/api/investigations/${state.current}`); renderAll();
        if (r.tool_calls.length) $("#chat").lastElementChild.appendChild(Object.assign(document.createElement("div"), { className: "tools",
          textContent: "Tools used: " + r.tool_calls.map((t) => t.tool + (t.args.connector ? `(${t.args.connector})` : "")).join(", ") }));
      } catch (err) { pending.textContent = "Error: " + err.message; }
    });
    $("#purge-btn").onclick = async () => {
      const r = await api("/api/retention/purge", { method: "POST" });
      alert(`Retention ${r.retention_days} days: removed ${r.purged_investigations} old investigation(s).`); loadList();
    };
    $("#providers-btn").onclick = async () => {
      const p = (await api("/api/providers")).providers;
      $("#providers").innerHTML = `<table><tr><th>Provider</th><th>API</th><th>Status</th><th>Notes</th></tr>` +
        p.map((x) => `<tr><td><a href="${esc(safeUrl(x.url))}" target="_blank" rel="noopener noreferrer">${esc(x.name)}</a></td><td>${esc(x.api)}</td><td>${esc(x.status.replace(/_/g, " "))}</td><td class="muted">${esc(x.notes)}</td></tr>`).join("") + `</table>`;
      $("#providers-dialog").showModal();
    };
    $("#providers-close").onclick = () => $("#providers-dialog").close();
  }

  bind();
  loadStatus().then(loadList).catch((e) => { $("#llm-status").textContent = "Error: " + e.message; });
})();
