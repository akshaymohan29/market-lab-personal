const swingSession = time => Math.floor((time + 19800) / 86400);

// A portfolio row is a completed allocation. Replaying the stock alone can
// select extra signals and always uses a different reference size for costs.
const BREADTH_SAVED = "breadth_saved";
function savedSwingChart(report, sym, entry) {
  const fills = report?.rows?.find(row => row.rule === BREADTH_STRATEGY)?.simulations;
  if (!["breadth_run30", "breadth_growth30"].includes(report?.exit) || report.limit !== 30 || report.goal_pct !== 10 || !Array.isArray(fills)) {
    throw Error("The 30-session Swing Lab report is unavailable. Refresh Swing Lab.");
  }
  const stamp = day => Date.parse(day + "T09:15:00+05:30") / 1000;
  const reasons = {target:"Target", time:"30-session limit", stop:"Stop", gap_stop:"Gap below stop"};
  const trades = fills.filter(t => t.symbol === sym).reverse().map(t => {
    if (!Number.isInteger(t.quantity) || !Number.isFinite(t.stop) || !Number.isFinite(t.net_r)) {
      throw Error("This report is missing the trade's position details. Refresh Swing Lab.");
    }
    return {
      side:1, status:"CLOSED", signal_date:t.signal, entry_date:t.bought, days:t.sessions,
      t_in:stamp(t.bought), t_out:stamp(t.sold), p_in:t.entry, p_out:t.exit, stop:t.stop, target:t.target,
      pct:Number(t.net_pct.toFixed(2)), R:t.net_r, goal_met:t.goal_met, reason:reasons[t.reason] || "Rule exit",
      quantity:t.quantity, debit:t.debit, pnl:t.pnl
    };
  });
  const selected = entry ? trades.find(t => t.entry_date === entry) : trades.at(-1);
  if (entry && !selected) throw Error("That entry is missing from the current report. Reopen the trade from Swing Lab.");
  return {sym, tf:"1d", swing:true, saved:true, as_of:report.through, strat:BREADTH_STRATEGY,
          exit:report.exit, exit_name:report.exit_label, trades, selected, summary:{n:trades.length}};
}

function savedSwingSummary(t) {
  if (!t) return '<div class="st none">No closed Swing Lab trades for this stock in the report.</div>';
  const date = time => new Date(time * 1000).toLocaleDateString("en-IN", {timeZone:"Asia/Kolkata", day:"numeric", month:"short", year:"numeric"});
  const cash = n => n.toLocaleString("en-IN", {style:"currency", currency:"INR"});
  return `<div class="st none">
    <b class="${t.goal_met ? "up" : t.pct < 0 ? "down" : ""}">${t.pct > 0 ? "+" : ""}${t.pct.toFixed(2)}% net${tradeGoalLabel(t)}</b>
    <div>Buy ${date(t.t_in)} · ${cash(t.p_in)}</div>
    <div>Sell ${date(t.t_out)} · ${cash(t.p_out)}</div>
    <div>${t.reason === "30-session limit" ? "Exit at the 30-session limit" : t.days + " sessions · " + t.reason}</div>
    <div>Stop ${cash(t.stop)} · Target ${cash(t.target)}</div>
    <div>${t.quantity} shares · Cost incl. fees ${cash(t.debit)}</div>
    <div>Net P&amp;L <b>${t.pnl > 0 ? "+" : ""}${cash(t.pnl)}</b></div>
  </div>`;
}

function swingTradePricePath(result, trade, chartData) {
  if (trade.price_path) return trade.price_path;
  // A running server may still send the older trade payload. Reuse its loaded daily chart.
  if (chartData?.tf !== "1d" || chartData.sym !== result.sym) return [];
  const entry = swingSession(trade.t_in), end = swingSession(trade.t_out);
  const candles = chartData.candles.filter(candle => {
    const session = swingSession(candle.time);
    return session >= entry && session <= end && candle.volume > 0;
  });
  if (!candles.length || candles.length !== trade.days ||
      swingSession(candles[0].time) !== entry || swingSession(candles.at(-1).time) !== end) return [];
  return candles.map(({time, close}, i) => {
    const date = new Date(swingSession(time) * 86400000).toISOString().slice(0, 10);
    return [date, i === candles.length - 1 ? trade.p_out : close];
  });
}

function drawSwingTradePrice(dialog, result, trade, chartData) {
  const host = dialog.querySelector(".trade-price-chart");
  const path = swingTradePricePath(result, trade, chartData);
  const points = path.map(([date, value]) => ({time: Date.parse(date) / 1000, value}));
  const readout = dialog.querySelector(".trade-price-readout");
  if (!points.length) {
    readout.textContent = "Daily price history is unavailable for this trade.";
    return;
  }
  host.hidden = false;
  const theme = getComputedStyle(dialog);
  const color = name => theme.getPropertyValue(name).trim();
  const cash = new Intl.NumberFormat("en-IN", {style: "currency", currency: "INR"});
  const percent = new Intl.NumberFormat("en-IN", {
    style: "percent", signDisplay: "exceptZero", minimumFractionDigits: 2, maximumFractionDigits: 2,
  });
  const date = new Intl.DateTimeFormat("en-IN", {day: "numeric", month: "short", timeZone: "UTC"});
  const show = point => {
    const kind = trade.status === "CLOSED" && point.time === points.at(-1).time ? "Exit" : "Close";
    const move = percent.format(point.value / trade.p_in - 1);
    readout.textContent = `${date.format(point.time * 1000)} · ${kind} ${cash.format(point.value)} · ${move} vs entry${result.saved ? " before costs" : ""}`;
  };
  const chart = LightweightCharts.createChart(host, {
    autoSize: true,
    layout: {background: {color: color("--surface")}, textColor: color("--subtle"), fontSize: 10},
    grid: {vertLines: {visible: false}, horzLines: {color: color("--border")}},
    rightPriceScale: {borderVisible: false, scaleMargins: {top: 0.15, bottom: 0.15}},
    timeScale: {borderVisible: false},
    handleScroll: false,
    handleScale: false,
  });
  const line = chart.addLineSeries({
    color: color("--accent"), lineWidth: 2, priceLineVisible: false,
    pointMarkersVisible: points.length === 1,
    lastValueVisible: false,
    autoscaleInfoProvider(original) {
      const scale = original();
      if (scale?.priceRange) {
        scale.priceRange.minValue = Math.min(scale.priceRange.minValue, trade.p_in);
        scale.priceRange.maxValue = Math.max(scale.priceRange.maxValue, trade.p_in);
      }
      return scale;
    },
  });
  line.setData(points);
  line.createPriceLine({price: trade.p_in, color: color("--subtle"), lineWidth: 1,
                        lineStyle: LightweightCharts.LineStyle.Dashed, axisLabelVisible: true, title: "Entry"});
  chart.timeScale().setVisibleLogicalRange({from: -0.7, to: points.length - 0.3});
  show(points.at(-1));
  chart.subscribeCrosshairMove(event => show(event.seriesData.get(line) || points.at(-1)));
  dialog.addEventListener("close", () => chart.remove(), {once: true});
}

async function fetchTradeData(url) {
  const response = await fetch(url, {signal: AbortSignal.timeout(45000)});
  const result = await response.json();
  if (!response.ok || result.error) throw Error(result.error || "Strategy request failed.");
  return result;
}

function createSwingChartStudy(legend, getChart) {
  const colors = ["#7c3aed", "#0e7490", "#a16207"];
  const lines = [];

  function show(result, sessions) {
    const chart = getChart();
    for (const line of lines) line?.setData([]);
    legend.replaceChildren();
    legend.hidden = true;
    if (!chart || !result?.indicators) return;

    const addLabel = (text, color) => {
      const label = document.createElement("span");
      label.textContent = text;
      if (color) label.style.color = color;
      legend.append(label);
    };
    const {series, readings} = result.indicators;
    if (sessions) {
      series.forEach(({label, points}, i) => {
        const color = result.strat === BREADTH_STRATEGY ? BREADTH_COLOR : colors[i % colors.length];
        const data = [];
        for (const [stamp, value] of points) {
          const time = sessions.get(swingSession(stamp));
          if (time !== undefined) data.push({time, value});
        }
        if (!data.length) return;
        if (lines[i]) lines[i].applyOptions({color});
        else lines[i] = chart.addLineSeries({color, lineWidth:1, priceLineVisible:false, lastValueVisible:false});
        lines[i].setData(data);
        addLabel(`${label} ₹${data.at(-1).value}`, color);
      });
    } else if (series.length) {
      addLabel("Swing indicators and trades are plotted on the daily chart");
    }
    for (const {label, value, unit} of readings) addLabel(`${label} ${value}${unit}`);
    legend.hidden = !legend.childElementCount;
  }

  return {show};
}

// Check the original candle coordinates before fitting labels inside the plot.
// An open trade may start to the left of the window and still be active in it.
function visibleTradeSpan(trade, scale, width, tradeBar) {
  const pending = trade.status === "SIGNAL";
  const start = scale.timeToCoordinate(tradeBar(pending ? trade.signal_ts ?? trade.t_in : trade.t_in));
  if (start == null || start >= width || (pending && start < 0)) return null;
  const end = trade.status === "CLOSED" ? scale.timeToCoordinate(tradeBar(trade.t_out)) : width - 2;
  if (end == null || end < 0) return null;
  return {start:pending ? Math.max(0, Math.min(start + 6, width - 70)) : start, end};
}

function visibleSwingSetup(result, scale, sessions) {
  if (result.state?.state !== "FORMING") return false;
  const stamp = sessions?.get(swingSession(Date.parse(result.as_of) / 1000));
  if (stamp == null) return false;
  const x = scale.timeToCoordinate(stamp);
  return x != null && x >= 0 && x < scale.width();
}

function drawSwingSetup(ctx, trade, series, scale, width, time) {
  if (!trade.setup_label || !Number.isFinite(trade.setup_level)) return;
  const x = scale.timeToCoordinate(time), y = series.priceToCoordinate(trade.setup_level);
  if (x == null || y == null || x < 0 || x > width) return;
  ctx.fillStyle = "#7c3aed";
  ctx.fillRect(x - 3, y - 2, 7, 4);
  ctx.font = "700 10px JetBrains Mono, monospace";
  ctx.fillText(`${trade.setup_label} ${trade.setup_level}`, x + 5, y - 5);
}

function swingRiskReward(entry, stop, target) {
  if (target == null) return "";
  const risk = Math.abs(entry - stop), reward = Math.abs(target - entry);
  if (!risk || !reward) return "";
  const total = risk + reward;
  return `<div class="rr"><i style="width:${risk / total * 100}%;background:#dc2626"></i><i style="width:${reward / total * 100}%;background:#16a34a"></i></div>
    <div class="rrl"><span class="down">Risk ₹${risk.toFixed(2)} (${(risk / entry * 100).toFixed(1)}%)</span><b>1 : ${(reward / risk).toFixed(1)}</b><span class="up">Reward ₹${reward.toFixed(2)} (${(reward / entry * 100).toFixed(1)}%)</span></div>`;
}

function renderSwingState(result) {
  const st = result.state;
  if (!st) return "";
  const date = /^\d{4}-\d{2}-\d{2}$/.test(result.as_of) ? result.as_of : "";
  const day = date ? `<div class="${result.history_stale ? "down" : "muted"}">${result.history_stale ? "Daily data delayed · through" : "Daily close ·"} ${date}</div>` : "";
  let market = "";
  if (st.market_filter) {
    const note = st.market_available === false ? "Nifty daily data unavailable for this session"
      : st.mkt_up ? "Nifty above its 200-day average" : "Market filter waiting for Nifty above its 200-day average";
    market = `<div class="${st.mkt_up ? "up" : "down"}">${note}</div>`;
  }
  const levels = `Initial stop ₹${st.stop}${st.target != null ? ` · Target ₹${st.target}` : ""}`;
  if (st.state === "SIGNAL") {
    const entryPending = !result.history_stale && !st.entry_session_started;
    const title = result.history_stale ? "Historical signal" : st.entry_session_started ? "Signal · awaiting daily replay" : "Signal · next session open";
    return `<div class="st sig"><b>${title}</b>${day}
      <div>${entryPending ? "Estimated entry" : "Signal close"} ₹${st.p_in} · ${levels}</div>${swingRiskReward(st.p_in, st.stop, st.target)}${market}</div>`;
  }
  if (st.state === "OPEN") return `<div class="st open"><b>Open simulated trade</b>${day}
    <div>Entry ₹${st.p_in} · ${levels}</div>${swingRiskReward(st.p_in, st.stop, st.target)}</div>`;
  if (st.state === "FORMING") return `<div class="st forming"><b>Setup forming · waiting for a close above ₹${st.trigger}</b>${day}
    <div>${st.dist_pct}% away · volume ≥ 1.3× average</div><div>${levels}</div>${swingRiskReward(st.trigger, st.stop, st.target)}${market}</div>`;
  const check = (met, label) => `<span class="${met ? "up" : "down"}">${met ? "✓" : "✗"} ${label}</span>`;
  const vcpChecks = st.trend === undefined ? "" : `<div class="chk">${check(st.trend, "Uptrend (200/50/20)")}${check(st.near_high, "Near 52-week high")}${check(st.tight, "Tight 10-day base")}</div>`;
  return `<div class="st none"><b>No open trade or new signal</b>${day}${vcpChecks}${market}</div>`;
}
