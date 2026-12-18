const swingSession = time => Math.floor((time + 19800) / 86400);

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
        const color = colors[i % colors.length];
        const data = [];
        for (const [stamp, value] of points) {
          const time = sessions.get(swingSession(stamp));
          if (time !== undefined) data.push({time, value});
        }
        if (!data.length) return;
        lines[i] ??= chart.addLineSeries({color, lineWidth:1, priceLineVisible:false, lastValueVisible:false});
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
