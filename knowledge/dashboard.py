"""Single-page dashboard served by the API (no build step)."""

DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Guardrailed SDLC</title>
<style>
  :root { --bg:#0b1020; --card:#141b30; --line:#26304d; --text:#e6ebff; --muted:#93a0c4; --ok:#3ddc97; --warn:#ffb454; --bad:#ff6b6b; }
  * { box-sizing: border-box; }
  body { margin:0; font:14px/1.5 ui-monospace, SFMono-Regular, Menlo, monospace; background:var(--bg); color:var(--text); }
  main { max-width:1080px; margin:0 auto; padding:32px 20px 64px; }
  h1 { font-size:22px; margin:0 0 4px; }
  p.sub { color:var(--muted); margin:0 0 24px; }
  .card { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:16px; margin-bottom:16px; }
  .row { display:flex; gap:12px; flex-wrap:wrap; align-items:center; }
  input[type=text] { flex:1; min-width:220px; background:#0d1426; color:var(--text); border:1px solid var(--line); border-radius:8px; padding:10px 12px; }
  button { background:#3b82f6; color:white; border:0; border-radius:8px; padding:10px 16px; cursor:pointer; font-weight:600; }
  button:disabled { opacity:.6; cursor:wait; }
  label { color:var(--muted); }
  table { width:100%; border-collapse:collapse; }
  th, td { text-align:left; padding:8px 6px; border-bottom:1px solid var(--line); font-size:13px; }
  th { color:var(--muted); font-weight:500; }
  .pill { display:inline-block; padding:2px 8px; border-radius:999px; background:#1d2742; font-size:12px; }
  .pill.ok { color:var(--ok); } .pill.bad { color:var(--bad); } .pill.warn { color:var(--warn); }
  .kv { display:grid; grid-template-columns:repeat(auto-fit,minmax(160px,1fr)); gap:12px; }
  .kv div { background:#0d1426; border:1px solid var(--line); border-radius:10px; padding:12px; }
  .kv b { display:block; font-size:18px; margin-top:4px; }
  .muted { color:var(--muted); }
  pre { white-space:pre-wrap; background:#0d1426; border:1px solid var(--line); border-radius:8px; padding:12px; font-size:12px; }
</style>
</head>
<body>
<main>
  <h1>Hybrid Guardrailed Agentic SDLC</h1>
  <p class="sub">LLMs propose. Deterministic code decides. Runs offline; Postgres is optional.</p>

  <form class="card" id="run-form">
    <div class="row">
      <input type="text" id="ticket" value="Add refund confirmation dialog" maxlength="200" placeholder="Ticket" />
      <button id="run">Run pipeline</button>
    </div>
    <div class="row" style="margin-top:10px">
      <label><input type="checkbox" id="hallucination" /> inject a hallucinated symbol (recovers)</label>
      <label><input type="checkbox" id="failure" /> inject a hard failure (escalates)</label>
    </div>
  </form>

  <div class="card" id="summary" style="display:none">
    <div class="kv" id="stats"></div>
  </div>

  <div class="card" id="nodes" style="display:none">
    <table>
      <thead><tr><th>Node</th><th>Model</th><th>p(hard)</th><th>Attempts</th><th>Guard</th><th>Cost</th></tr></thead>
      <tbody id="node-rows"></tbody>
    </table>
  </div>

  <div class="card" id="escalation" style="display:none">
    <h3 style="margin:0 0 8px">Escalation packet</h3>
    <div id="escalation-body"></div>
  </div>

  <div class="card" id="scorecard" style="display:none">
    <h3 style="margin:0 0 8px">Scorecard</h3>
    <pre id="scorecard-body"></pre>
  </div>
</main>
<script>
const $ = (id) => document.getElementById(id);
const esc = (value) => String(value ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

async function run() {
  $("run").disabled = true;
  try {
    const res = await fetch("/pipeline/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ticket: $("ticket").value,
        inject_hallucination: $("hallucination").checked,
        inject_failure: $("failure").checked,
      }),
    });
    const run = await res.json();
    render(run);
    try {
      const card = await (await fetch("/metrics/scorecard?session_id=" + encodeURIComponent(run.session_id))).json();
      $("scorecard").style.display = "block";
      $("scorecard-body").textContent = JSON.stringify(card, null, 2);
    } catch (err) { /* scorecard is best effort offline */ }
  } finally {
    $("run").disabled = false;
  }
}

function render(run) {
  $("summary").style.display = "block";
  const tier = run.status === "done" ? "ok" : (run.status === "escalated" ? "warn" : "bad");
  $("stats").innerHTML = [
    ["status", '<span class="pill ' + tier + '">' + esc(run.status) + "</span>"],
    ["session", "<b style='font-size:12px'>" + esc(run.session_id) + "</b>"],
    ["cost", "<b>$" + Number(run.cost.spent_usd).toFixed(4) + "</b>"],
    ["baseline", "<b>$" + Number(run.cost.baseline_usd).toFixed(4) + "</b>"],
    ["saved", "<b>" + Number(run.cost.saved_pct).toFixed(1) + "%</b>"],
    ["models", "<b>" + run.model_calls.small + " small / " + run.model_calls.large + " large</b>"],
  ].map(([k, v]) => "<div><span class='muted'>" + k + "</span>" + v + "</div>").join("");

  $("nodes").style.display = "block";
  $("node-rows").innerHTML = run.nodes.map((node) => {
    const guard = node.guard_ok === false ? '<span class="pill bad">blocked</span>' :
      (node.guard_ok ? '<span class="pill ok">pass</span>' : '<span class="pill">n/a</span>');
    return "<tr><td>" + esc(node.node) + "</td><td>" + esc(node.model || "-") + "</td><td>" +
      (node.p_hard != null ? Number(node.p_hard).toFixed(2) : "-") + "</td><td>" + esc(node.attempts ?? "-") +
      "</td><td>" + guard + "</td><td>" + (node.cost_usd != null ? "$" + Number(node.cost_usd).toFixed(5) : "-") + "</td></tr>";
  }).join("");

  const escPacket = run.escalation;
  $("escalation").style.display = escPacket ? "block" : "none";
  if (escPacket) {
    $("escalation-body").innerHTML = "<p><b>" + esc(escPacket.reason) + "</b> packet " + esc(escPacket.packet_id) +
      " saved=" + esc(escPacket.saved) + "</p><ul>" + escPacket.next_steps.map((s) => "<li>" + esc(s) + "</li>").join("") + "</ul>";
  }
}

$("run-form").addEventListener("submit", (event) => { event.preventDefault(); run(); });
</script>
</body>
</html>
"""
