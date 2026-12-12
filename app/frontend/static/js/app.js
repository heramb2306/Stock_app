/* SmartStock AI Frontend Controller */

const state = {
  activeTab: "home",
  isLight: false,
  chartData: null,
  enabledIndicators: {
    vwap: true,
    ema_9: false,
    ema_20: true,
    ema_50: true,
    ema_200: false,
    sma_20: false,
    sma_50: false,
    bollinger: false,
    supertrend: true,
    sr: true,
    rsi: true,
    macd: false,
    adx: false,
    atr: false,
  },
};

function switchTab(tabId) {
  state.activeTab = tabId;
  document.querySelectorAll(".nav-tab-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabId);
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === `tab-${tabId}`);
  });
}

function toggleTheme() {
  state.isLight = !state.isLight;
  document.body.classList.toggle("light-theme", state.isLight);
  localStorage.setItem("smartstock_theme", state.isLight ? "light" : "dark");
  if (state.chartData) {
    window.SmartCharts.renderChart("plotlyChart", state.chartData, state.enabledIndicators, state.isLight);
  }
}

function renderRecommendationCard(card) {
  if (!card || !card.has_recommendation) {
    return `<div class="card-box"><p class="muted-xs">${(card && card.message) || "No suitable setup currently available."}</p></div>`;
  }
  const dirClass = card.direction === "BEARISH" ? "dir-bear" : "dir-bull";
  const reasonsHtml = (card.why_selected || []).map((r) => `<li>${r}</li>`).join("");
  const invHtml = (card.invalidations || []).map((r) => `<li>${r}</li>`).join("");
  return `
    <div class="card-box">
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <div>
          <strong>${card.symbol}</strong> <span class="badge-pill">${card.exchange}</span>
          <span class="badge-pill">${card.module} (${card.timeframe})</span>
        </div>
        <span class="${dirClass}">${card.direction}</span>
      </div>
      <div class="stat-grid" style="margin-top:0.6rem;">
        <div class="stat-tile"><div class="stat-label">Internal Score</div><div class="stat-value">${card.internal_score}/100</div></div>
        <div class="stat-tile"><div class="stat-label">Entry Zone</div><div class="stat-value">${card.entry_zone}</div></div>
        <div class="stat-tile"><div class="stat-label">Stop-Loss</div><div class="stat-value">${card.stop_loss ?? "N/A"}</div></div>
        <div class="stat-tile"><div class="stat-label">Targets / R:R</div><div class="stat-value">${card.target_1 ?? "N/A"} / ${card.target_2 ?? "N/A"} (${card.risk_reward})</div></div>
      </div>
      <p class="muted-xs" style="margin-top:0.45rem;"><strong>Confidence:</strong> ${card.confidence_level} — ${card.confidence_explanation}</p>
      <p class="muted-xs"><strong>Why selected:</strong></p>
      <ul class="muted-xs">${reasonsHtml}</ul>
      <p class="muted-xs"><strong>Invalidation:</strong></p>
      <ul class="muted-xs">${invHtml}</ul>
      <div style="display:flex;justify-content:space-between;align-items:center;margin-top:0.5rem;">
        <span class="muted-xs">Source: ${card.data_source} | ${card.data_timestamp}</span>
        <button class="btn-primary-sm" onclick="openSymbolChart('${card.symbol}', '${card.exchange}')">View Chart</button>
      </div>
    </div>
  `;
}

async function loadDashboard() {
  try {
    const res = await fetch("/api/dashboard");
    const data = await res.json();

    document.getElementById("mktRegime").textContent = data.market.regime;
    document.getElementById("mktSummary").textContent = data.market.summary;
    document.getElementById("lastUpdated").textContent = `Updated: ${data.market.last_updated}`;
    document.getElementById("strongSectors").textContent =
      (data.market.strong_sectors && data.market.strong_sectors.join(", ")) || "No sector feed active yet";

    const idxWrap = document.getElementById("indicesGrid");
    idxWrap.innerHTML = (data.market.indices || [])
      .map(
        (idx) => `
        <div class="stat-tile">
          <div class="stat-label">${idx.name} (${idx.exchange})</div>
          <div class="stat-value">${idx.last_price !== null ? idx.last_price : (idx.change_pct !== null ? idx.change_pct + "%" : "Awaiting feed")}</div>
        </div>`
      )
      .join("");

    const topWrap = document.getElementById("topOpportunities");
    if (!data.recommendations || data.recommendations.length === 0) {
      topWrap.innerHTML = `<div class="card-box"><p>No suitable setup currently available.</p></div>`;
    } else {
      topWrap.innerHTML = data.recommendations.map(renderRecommendationCard).join("");
    }

    ["scalping", "intraday", "swing", "longterm"].forEach((mod) => {
      const container = document.getElementById(`list-${mod}`);
      const items = (data.by_module && data.by_module[mod]) || [];
      container.innerHTML =
        items.length > 0
          ? items.map(renderRecommendationCard).join("")
          : `<div class="card-box"><p>No suitable setup currently available.</p></div>`;
    });
  } catch (err) {
    console.error("Failed to load dashboard:", err);
  }
}

async function openSymbolChart(symbol, exchange) {
  switchTab("charts");
  document.getElementById("chartSymbolInput").value = symbol;
  document.getElementById("chartExchangeInput").value = exchange || "NSE";
  await fetchChart();
}

async function fetchChart() {
  const symbol = document.getElementById("chartSymbolInput").value.trim().toUpperCase() || "SBIN";
  const exchange = document.getElementById("chartExchangeInput").value;
  const timeframe = document.getElementById("chartTimeframeInput").value;
  const res = await fetch(`/api/chart?symbol=${encodeURIComponent(symbol)}&exchange=${encodeURIComponent(exchange)}&timeframe=${encodeURIComponent(timeframe)}`);
  state.chartData = await res.json();
  window.SmartCharts.renderChart("plotlyChart", state.chartData, state.enabledIndicators, state.isLight);
}

async function calcPositionSize() {
  const payload = {
    capital: parseFloat(document.getElementById("riskCapital").value || "100000"),
    max_risk_pct: parseFloat(document.getElementById("riskPct").value || "1.0"),
    entry_price: parseFloat(document.getElementById("riskEntry").value || "0"),
    stop_loss: parseFloat(document.getElementById("riskStop").value || "0"),
  };
  const res = await fetch("/api/risk/position-size", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  document.getElementById("riskOutput").textContent = data.allowed
    ? `Allowed Qty: ${data.quantity} shares | Position Value: INR ${data.position_value_inr} | Max Risk: INR ${data.actual_risk_inr}`
    : `Blocked: ${(data.reasons || []).join(" ")}`;
}

document.addEventListener("DOMContentLoaded", () => {
  if (localStorage.getItem("smartstock_theme") === "light") {
    state.isLight = true;
    document.body.classList.add("light-theme");
  }

  document.querySelectorAll(".nav-tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  document.querySelectorAll("[data-ind]").forEach((cb) => {
    cb.checked = !!state.enabledIndicators[cb.dataset.ind];
    cb.addEventListener("change", () => {
      state.enabledIndicators[cb.dataset.ind] = cb.checked;
      if (state.chartData) {
        window.SmartCharts.renderChart("plotlyChart", state.chartData, state.enabledIndicators, state.isLight);
      }
    });
  });

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/static/sw.js").catch(() => {});
  }

  loadDashboard();
  fetchChart();
});
async function addWatchlistSymbol() {
  const symbol = document.getElementById("wlSymbol").value.trim().toUpperCase();
  const exchange = document.getElementById("wlExchange").value;
  const notes = document.getElementById("wlNotes").value.trim();
  if (!symbol) return;
  await fetch("/api/watchlist", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ symbol, exchange, notes }),
  });
  document.getElementById("wlSymbol").value = "";
  document.getElementById("wlNotes").value = "";
  await loadDashboard();
}

async function importChartinkCsv() {
  const csvText = document.getElementById("chartinkCsvInput").value;
  const alertName = document.getElementById("chartinkAlertName").value || "Chartink CSV Import";
  await fetch("/api/chartink/csv", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ csv_text: csvText, alert_name: alertName }),
  });
  await loadDashboard();
}

async function runBuiltinScan() {
  await fetch("/api/screener/builtin?exchange=NSE", { method: "POST" });
  await loadDashboard();
}

async function openPaperTradeUi() {
  const payload = {
    symbol: document.getElementById("ptSymbol").value.trim().toUpperCase() || "SBIN",
    exchange: "NSE",
    side: document.getElementById("ptSide").value,
    quantity: parseInt(document.getElementById("ptQty").value || "10", 10),
    entry_price: parseFloat(document.getElementById("ptEntry").value || "850"),
    stop_loss: parseFloat(document.getElementById("ptStop").value || "835"),
  };
  await fetch("/api/paper-trades/open", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  await loadDashboard();
}

async function runBacktestUi() {
  const sym = document.getElementById("btSymbol").value.trim().toUpperCase() || "INFY";
  const res = await fetch(`/api/backtest?symbol=${encodeURIComponent(sym)}&style=SWING`);
  const data = await res.json();
  const s = data.summary;
  document.getElementById("btOutput").textContent =
    `${s.strategy_name} (${s.split_mode}): ${s.trades_tested} trades | Win Rate: ${s.win_rate_pct}% | PF: ${s.profit_factor ?? "N/A"} | Max DD: ${s.max_drawdown_pct}% | Net P&L: ${s.net_pnl}`;
}

async function saveBrokerSetting() {
  const active_broker = document.getElementById("brokerSelect").value;
  const res = await fetch("/api/settings/broker", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ active_broker }),
  });
  const data = await res.json();
  document.getElementById("settingsStatus").textContent =
    `Active Broker: ${data.active_broker} (${data.adapter_class}) | Live Order Placement: Disabled`;
}

const _origLoadDashboard = loadDashboard;
loadDashboard = async function () {
  await _origLoadDashboard();
  try {
    const res = await fetch("/api/dashboard");
    const data = await res.json();

    const wlEl = document.getElementById("watchlistItems");
    if (wlEl) {
      wlEl.innerHTML = (data.watchlist || []).length
        ? data.watchlist.map((w) => `<li><strong>${w.symbol}</strong> (${w.exchange}) ${w.notes ? "- " + w.notes : ""}</li>`).join("")
        : "<li>No watchlist symbols saved yet.</li>";
    }

    const alertsEl = document.getElementById("chartinkAlertsList");
    if (alertsEl) {
      alertsEl.innerHTML = (data.alerts || []).length
        ? data.alerts
            .slice(0, 10)
            .map((a) => `<li><strong>${a.symbol}</strong> (${a.exchange}) @ ${a.trigger_price ?? "N/A"} — <em>${a.alert_name}</em> [${a.source_type}]</li>`)
            .join("")
        : "No Chartink alerts received yet.";
    }

    const ptSumEl = document.getElementById("paperSummaryBox");
    if (ptSumEl && data.paper_summary) {
      const ps = data.paper_summary;
      ptSumEl.textContent = `Capital: INR ${ps.starting_capital} | Realized P&L: INR ${ps.realized_pnl} | Equity: INR ${ps.current_equity} | Open Trades: ${ps.open_trades}`;
    }
  } catch (e) {
    console.error(e);
  }
};
