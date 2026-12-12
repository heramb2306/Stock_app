/* Interactive Plotly Candlestick + Volume + Toggleable Indicators for Mobile & Desktop */

window.SmartCharts = (function () {
  function renderChart(containerId, payload, enabledIndicators, isLight) {
    const el = document.getElementById(containerId);
    if (!el || !payload || !payload.candles || payload.candles.length === 0) {
      if (el) {
        el.innerHTML = "<p class='muted-xs'>No candle data available for chart.</p>";
      }
      return;
    }

    const c = payload.candles;
    const x = c.map((r) => r.timestamp);
    const traces = [
      {
        type: "candlestick",
        x: x,
        open: c.map((r) => r.open),
        high: c.map((r) => r.high),
        low: c.map((r) => r.low),
        close: c.map((r) => r.close),
        name: payload.symbol || "Price",
        xaxis: "x",
        yaxis: "y",
        increasing: { line: { color: "#22c55e" } },
        decreasing: { line: { color: "#ef4444" } },
      },
      {
        type: "bar",
        x: x,
        y: c.map((r) => r.volume),
        name: "Volume",
        xaxis: "x",
        yaxis: "y2",
        marker: { color: "rgba(56, 189, 248, 0.35)" },
      },
    ];

    const overlaySpecs = [
      { key: "vwap", label: "VWAP", color: "#f59e0b" },
      { key: "ema_9", label: "EMA 9", color: "#38bdf8" },
      { key: "ema_20", label: "EMA 20", color: "#a855f7" },
      { key: "ema_50", label: "EMA 50", color: "#ec4899" },
      { key: "ema_200", label: "EMA 200", color: "#eab308" },
      { key: "sma_20", label: "SMA 20", color: "#14b8a6" },
      { key: "sma_50", label: "SMA 50", color: "#f97316" },
      { key: "supertrend", label: "Supertrend", color: "#10b981" },
    ];

    overlaySpecs.forEach((spec) => {
      if (enabledIndicators[spec.key]) {
        traces.push({
          type: "scatter",
          mode: "lines",
          x: x,
          y: c.map((r) => r[spec.key]),
          name: spec.label,
          xaxis: "x",
          yaxis: "y",
          line: { width: 1.5, color: spec.color },
        });
      }
    });

    if (enabledIndicators.bollinger) {
      traces.push(
        {
          type: "scatter",
          mode: "lines",
          x: x,
          y: c.map((r) => r.bb_upper),
          name: "BB Upper",
          xaxis: "x",
          yaxis: "y",
          line: { width: 1, dash: "dot", color: "#94a3b8" },
        },
        {
          type: "scatter",
          mode: "lines",
          x: x,
          y: c.map((r) => r.bb_lower),
          name: "BB Lower",
          xaxis: "x",
          yaxis: "y",
          line: { width: 1, dash: "dot", color: "#94a3b8" },
        }
      );
    }

    if (enabledIndicators.sr) {
      const last = c[c.length - 1];
      if (last.recent_high_20 != null) {
        traces.push({
          type: "scatter",
          mode: "lines",
          x: [x[0], x[x.length - 1]],
          y: [last.recent_high_20, last.recent_high_20],
          name: "Resistance (20)",
          xaxis: "x",
          yaxis: "y",
          line: { width: 1.2, dash: "dash", color: "#ef4444" },
        });
      }
      if (last.recent_low_20 != null) {
        traces.push({
          type: "scatter",
          mode: "lines",
          x: [x[0], x[x.length - 1]],
          y: [last.recent_low_20, last.recent_low_20],
          name: "Support (20)",
          xaxis: "x",
          yaxis: "y",
          line: { width: 1.2, dash: "dash", color: "#22c55e" },
        });
      }
    }

    const hasSubOscillator = enabledIndicators.rsi || enabledIndicators.macd || enabledIndicators.adx || enabledIndicators.atr;
    if (enabledIndicators.rsi) {
      traces.push({
        type: "scatter",
        mode: "lines",
        x: x,
        y: c.map((r) => r.rsi_14),
        name: "RSI 14",
        xaxis: "x",
        yaxis: "y3",
        line: { width: 1.5, color: "#38bdf8" },
      });
    }
    if (enabledIndicators.macd) {
      traces.push(
        {
          type: "scatter",
          mode: "lines",
          x: x,
          y: c.map((r) => r.macd),
          name: "MACD",
          xaxis: "x",
          yaxis: "y3",
          line: { width: 1.3, color: "#22c55e" },
        },
        {
          type: "scatter",
          mode: "lines",
          x: x,
          y: c.map((r) => r.macd_signal),
          name: "MACD Signal",
          xaxis: "x",
          yaxis: "y3",
          line: { width: 1.3, color: "#f97316" },
        }
      );
    }
    if (enabledIndicators.adx) {
      traces.push({
        type: "scatter",
        mode: "lines",
        x: x,
        y: c.map((r) => r.adx_14),
        name: "ADX 14",
        xaxis: "x",
        yaxis: "y3",
        line: { width: 1.3, color: "#eab308" },
      });
    }
    if (enabledIndicators.atr) {
      traces.push({
        type: "scatter",
        mode: "lines",
        x: x,
        y: c.map((r) => r.atr_14),
        name: "ATR 14",
        xaxis: "x",
        yaxis: "y3",
        line: { width: 1.3, color: "#ec4899" },
      });
    }

    const bg = isLight ? "#ffffff" : "#111827";
    const fg = isLight ? "#0f172a" : "#f8fafc";
    const grid = isLight ? "#e2e8f0" : "#1e293b";

    const layout = {
      paper_bgcolor: bg,
      plot_bgcolor: bg,
      font: { color: fg, size: 11 },
      margin: { l: 42, r: 16, t: 28, b: 28 },
      height: hasSubOscillator ? 520 : 410,
      dragmode: "pan",
      showlegend: true,
      legend: { orientation: "h", y: 1.08, x: 0 },
      xaxis: { rangeslider: { visible: false }, gridcolor: grid },
      yaxis: {
        domain: hasSubOscillator ? [0.36, 1.0] : [0.24, 1.0],
        gridcolor: grid,
      },
      yaxis2: {
        domain: hasSubOscillator ? [0.20, 0.34] : [0.0, 0.21],
        gridcolor: grid,
        title: "Vol",
      },
    };

    if (hasSubOscillator) {
      layout.yaxis3 = {
        domain: [0.0, 0.18],
        gridcolor: grid,
        title: "Osc",
      };
    }

    Plotly.newPlot(el, traces, layout, {
      responsive: true,
      displaylogo: false,
      scrollZoom: true,
    });
  }

  return { renderChart };
})();
