/**
 * Vanilla JavaScript Cost & Budget Observability Meter
 * Connects to GET /metrics/stream via Server-Sent Events (SSE).
 */

class DashboardCostMeter {
  constructor(sessionId, apiBaseUrl = "http://localhost:8000") {
    this.sessionId = sessionId;
    this.apiBaseUrl = apiBaseUrl;
    this.eventSource = null;
    this.retryDelayMs = 2000;
  }

  connect() {
    const url = `${this.apiBaseUrl}/metrics/stream?session_id=${encodeURIComponent(this.sessionId)}`;
    console.log(`Connecting to metrics stream: ${url}`);

    this.eventSource = new EventSource(url);

    this.eventSource.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        this.updateUI(data);
      } catch (err) {
        console.error("Failed to parse SSE payload", err);
      }
    };

    this.eventSource.onerror = (err) => {
      console.warn("SSE connection lost. Reconnecting in " + this.retryDelayMs + "ms...", err);
      this.eventSource.close();
      setTimeout(() => this.connect(), this.retryDelayMs);
    };
  }

  updateUI(data) {
    // 1. Total Spend & Savings
    const totalCostEl = document.getElementById("total-cost");
    if (totalCostEl) totalCostEl.textContent = `$${data.total_usd.toFixed(4)}`;

    const savedPctEl = document.getElementById("saved-pct");
    if (savedPctEl) savedPctEl.textContent = `${data.saved_pct.toFixed(1)}%`;

    // 2. Budget State Banner
    const budgetStateEl = document.getElementById("budget-state");
    if (budgetStateEl && data.budget) {
      budgetStateEl.textContent = `Budget: ${data.budget.state.toUpperCase()} ($${data.budget.spent_usd.toFixed(2)} / $${data.budget.limit_usd.toFixed(2)})`;
      budgetStateEl.className = `badge-${data.budget.state}`;
    }

    // 3. Per-Node Table Rendering
    const tbody = document.getElementById("node-metrics-body");
    if (tbody && Array.isArray(data.by_node)) {
      tbody.innerHTML = "";
      data.by_node.forEach((node) => {
        const tr = document.createElement("tr");
        tr.innerHTML = `
          <td>${node.node}</td>
          <td>${node.model}</td>
          <td>${node.calls}</td>
          <td>${node.tokens_in} / ${node.tokens_out}</td>
          <td>$${node.usd.toFixed(4)}</td>
          <td>${node.avg_p_hard.toFixed(2)}</td>
        `;
        tbody.appendChild(tr);
      });
    }
  }

  disconnect() {
    if (this.eventSource) {
      this.eventSource.close();
      this.eventSource = null;
    }
  }
}

if (typeof window !== "undefined") {
  window.DashboardCostMeter = DashboardCostMeter;
}
