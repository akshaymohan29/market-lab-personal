const BREADTH_STRATEGY = "Market-wide dip in an uptrend";
const BREADTH_COLOR = "#a21caf";

function swingExitLabel(exit, label) {
  if (exit === "breadth_growth30") return "Experimental revision · +20.5% price or 30 sessions";
  if (exit === "breadth_run30") return "Earlier version · +10.5% price or 30 sessions";
  if (exit === "breadth_price30") return "Earlier version · +10% price or 30 sessions";
  return label;
}

function swingExitChoices(exits, strategy) {
  return Object.entries(exits).filter(([key]) => !key.startsWith("breadth_") || strategy === BREADTH_STRATEGY)
    .map(([key, label]) => [key, swingExitLabel(key, label)]);
}

function createStrategyExitMemory() {
  const exits = new Map();
  return Object.freeze({
    remember(strategy, exit) {
      // An unresolved custom default should not hide the catalogue's version.
      if (strategy && !(strategy === BREADTH_STRATEGY && !exit)) exits.set(strategy, exit || "");
    },
    choose(strategy, {explicit, ranked, defaults = {}} = {}) {
      return explicit ?? exits.get(strategy) ?? ranked ?? defaults[strategy] ?? "";
    }
  });
}

function breadthScore(summary) {
  if (!summary.goal_pct) {
    return '<div class="warn">This server still counts any profit. Restart Market Lab and refresh for the 10% net goal and 30-session exit.</div>';
  }
  const s = summary;
  const rate = s.win == null ? "–" : s.win + "%";
  const avg = s.avg_net == null ? "–" : (s.avg_net > 0 ? "+" : "") + s.avg_net + "%";
  return `<div class="ts"><div>≥${s.goal_pct}% net / trade<b>${s.wins}/${s.n} · ${rate}</b></div>
    <div>≥${s.goal_pct}% price gain<b>${s.price_runs}/${s.n}</b></div><div>Avg net / trade<b>${avg}</b></div></div>
    <div class="muted">Goal per closed trade · ≥${s.goal_pct}% after costs${s.goal_sessions ? " within " + s.goal_sessions + " sessions" : ""} · Other gains ${s.profitable - s.wins} · Total ${s.totR ?? 0}R</div>`;
}

function tradeGoalLabel(trade) {
  if (trade.goal_met == null) return "";
  if (!trade.goal_met && trade.days > 30) return " · Beyond 30 sessions";
  return trade.goal_met ? " · Goal met" : " · Below goal";
}

// Shared by the standalone chart pages and their dashboard shadow roots.
function createStrategyPicker(select, button, menu) {
  let previous = "";
  let prefix = "", lastKey = 0;
  const rows = () => Array.from(menu.children);
  const selected = () => menu.querySelector('[aria-checked="true"]');
  const close = () => {
    menu.hidden = true;
    button.setAttribute("aria-expanded", "false");
    prefix = "";
  };
  function open() {
    menu.hidden = false;
    const bounds = button.getBoundingClientRect();
    menu.style.left = Math.max(4, Math.min(bounds.left, innerWidth - menu.offsetWidth - 4)) - bounds.left + "px";
    button.setAttribute("aria-expanded", "true");
    (selected() || menu.firstElementChild)?.focus();
  }
  button.onmousedown = e => { if (!menu.hidden) e.preventDefault(); };
  button.onclick = () => menu.hidden ? open() : close();
  button.onkeydown = e => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      open();
    }
  };
  // Safari can blur a focused menu item before delivering a mouse click.
  menu.onmousedown = e => {
    const row = e.target.closest('[role="menuitemradio"]');
    if (row && e.button === 0) {
      e.preventDefault();
      row.focus();
    }
  };
  menu.onclick = e => {
    const row = e.target.closest('[role="menuitemradio"]');
    if (!row || row.getAttribute("aria-disabled") === "true") return;
    select.value = row.dataset.value;
    close();
    button.focus();
    select.dispatchEvent(new Event("change", {bubbles: true}));
  };
  menu.onkeydown = e => {
    const options = rows(), i = options.indexOf(e.target);
    let next;
    switch (e.key) {
      case "Escape":
        close();
        button.focus();
        e.stopPropagation();
        break;
      case "Tab":
        close();
        button.focus();
        return;
      case "Home": next = 0; break;
      case "End": next = options.length - 1; break;
      case "ArrowDown": next = (i + 1) % options.length; break;
      case "ArrowUp": next = (i + options.length - 1) % options.length; break;
      default:
        if (e.key.length !== 1 || e.key === " " || e.altKey || e.ctrlKey || e.metaKey) return;
        prefix = (performance.now() - lastKey < 650 ? prefix : "") + e.key.toLowerCase();
        lastKey = performance.now();
        next = options.findIndex(row => row.dataset.name.toLowerCase().startsWith(prefix));
    }
    e.preventDefault();
    options[next]?.focus();
  };
  button.parentElement.addEventListener("focusout", e => {
    if (!button.parentElement.contains(e.relatedTarget)) close();
  });
  document.addEventListener("pointerdown", e => {
    if (!menu.hidden && !e.composedPath().includes(button.parentElement)) close();
  });

  function render(names, candidate, value, top, {stock = false} = {}) {
    const ranked = new Map(top.map((row, i) => [row.strategy, {...row, rank: i + 1}]));
    const featured = stock ? [BREADTH_STRATEGY] : [];
    const ordered = [...new Set([...ranked.keys(), ...featured, candidate, ...names])];
    const choices = ordered.map(name => {
      const isCandidate = name === candidate;
      return {name, value: isCandidate ? "candidate" : name, label: (isCandidate ? "★ " : "") + name,
              score: ranked.get(name), needsRestart: stock && name === BREADTH_STRATEGY && !names.includes(name)};
    });
    // A leaderboard link can select the raw rule. Its filtered counterpart
    // keeps the rank badge and remains available when switching back.
    if (value === candidate) {
      choices.push({name:candidate, value:candidate, label:candidate + " (unfiltered)"});
    }
    const version = JSON.stringify(choices);
    if (previous !== version) {
      if (!menu.hidden) button.focus();
      close();
      select.replaceChildren();
      menu.replaceChildren();
      for (const choice of choices) {
        const {name, value, label, score, needsRestart} = choice;
        const option = new Option(label, value);
        const row = document.createElement("button");
        row.type = "button";
        row.tabIndex = -1;
        row.setAttribute("role", "menuitemradio");
        row.dataset.value = value;
        row.dataset.name = name;
        row.textContent = label;
        row.classList.toggle("breadth-strategy", name === BREADTH_STRATEGY);
        if (needsRestart) {
          option.disabled = true;
          row.setAttribute("aria-disabled", "true");
          const note = document.createElement("small");
          note.textContent = "Restart Market Lab to enable";
          row.append(note);
        } else if (score) {
          option.dataset.exit = score.exit_mode || "rr3_40";
          const badge = document.createElement("span");
          badge.className = "rank-badge rank-" + score.rank;
          badge.textContent = score.rank;
          badge.setAttribute("aria-hidden", "true");
          row.prepend(badge);
          const stats = document.createElement("small");
          stats.textContent = (score.avgR > 0 ? "+" : "") + score.avgR + "R · " + score.trades + " trades";
          row.append(stats);
          let openLabel = "";
          if (score.open_trade) {
            const open = document.createElement("span");
            open.className = "strategy-open";
            open.textContent = score.open_stale ? "● Last open" : "● Open";
            openLabel = "Simulated trade open as of " + score.open_as_of + " under the ranked exit";
            open.title = openLabel;
            row.append(open);
          }
          row.setAttribute("aria-label", "Rank " + score.rank + ", " + label + ", " + stats.textContent + (openLabel ? ", " + openLabel : ""));
        }
        select.add(option);
        menu.append(row);
      }
      previous = version;
    }
    select.value = value;
    for (const row of rows()) row.setAttribute("aria-checked", String(row.dataset.value === value));
    const label = select.selectedOptions[0]?.text || "Choose strategy";
    button.textContent = label + " ▾";
    button.classList.toggle("breadth-strategy", value === BREADTH_STRATEGY);
    button.setAttribute("aria-label", "Strategy, " + label);
  }
  return {render, close};
}

function renderStockRanking(status, enabled, result) {
  status.hidden = !enabled;
  if (!enabled) return;

  const ranks = result?.top_strategies;
  let detail;
  if (!result) {
    detail = "Checking completed daily history…";
  } else if (!Array.isArray(ranks)) {
    detail = result.note || "Rankings are unavailable.";
  } else if (ranks.length === 0) {
    detail = "No strategy reached 3 closed trades under its ranking exit.";
  } else if (ranks.length < 5) {
    detail = `${ranks.length} of 5 shown. Each strategy needs 3 closed trades under its ranking exit.`;
  } else {
    detail = "Ranked by average net R after costs. Market-wide dip uses its default exit. Other rules use 3R / 40 sessions.";
  }
  const message = "Top 5 swing strategies · " + detail +
    (ranks?.some(row => row.open_trade) ? " Open badges use the ranked exit and completed daily candles." : "");
  if (status.textContent !== message) status.textContent = message;
}

function renderOpenSwingTrade(result, trade) {
  if (!trade) return "";
  const closed = trade.status === "CLOSED";
  const direction = trade.side < 0 ? "short" : "long";
  const date = value => new Date(typeof value === "number" ? value * 1000 : value + "T12:00:00+05:30").toLocaleDateString("en-IN", {
    timeZone: "Asia/Kolkata", day: "numeric", month: "short", year: "numeric"
  });
  const price = value => value == null ? "—" : Number(value).toLocaleString("en-IN", {
    style: "currency", currency: "INR"
  });
  const movePct = value => {
    const entry = Number(trade.p_in), level = Number(value);
    if (!Number.isFinite(entry) || entry <= 0 || !Number.isFinite(level)) return null;
    const move = trade.side < 0 ? (entry / level - 1) * 100 : (level / entry - 1) * 100;
    return `${move > 0 ? "+" : ""}${move.toFixed(2)}%`;
  };
  const priceLevel = (value, {fromEntry = true} = {}) => {
    if (value == null) return "—";
    const pct = fromEntry ? movePct(value) : null;
    const color = pct == null ? "" : Number.parseFloat(pct) >= 0 ? "up" : "down";
    return `${price(value)}${pct == null ? "" : ` <small class="level-pct ${color}">${pct} vs ${trade.status === "SIGNAL" ? "estimate" : "entry"}</small>`}`;
  };
  const group = (title, fields) => `<section><h3>${title}</h3><dl>
    ${fields.map(([label, value]) => `<div><dt>${label}</dt><dd>${value}</dd></div>`).join("")}
    </dl></section>`;
  if (trade.status === "SIGNAL") {
    const escape = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[c]);
    const entry = Number(trade.p_in), risk = (entry - Number(trade.stop)) * (trade.side < 0 ? -1 : 1);
    const reward = trade.target == null ? null : (Number(trade.target) - entry) * (trade.side < 0 ? -1 : 1);
    const validRisk = Number.isFinite(entry) && entry > 0 && Number.isFinite(risk) && risk > 0;
    const ratio = validRisk && Number.isFinite(reward) && reward > 0 ? (reward / risk).toFixed(2) : null;
    const signalDate = date(trade.signal_date || trade.t_in);
    const title = result.history_stale ? "Historical signal" : result.state?.entry_session_started ? "Awaiting daily replay" : "Signal pending";
    const context = [];
    if (typeof trade.mkt_up === "boolean") context.push(["Nifty trend", trade.mkt_up ? "Above its 200-day average" : "Below its 200-day average"]);
    if (Number.isFinite(trade.rs63)) context.push(["63-session strength vs Nifty", (trade.rs63 > 0 ? "+" : "") + trade.rs63 + " pp"]);
    if (trade.setup_label && Number.isFinite(trade.setup_level) && trade.setup_level > 0) context.push(["Setup reference", escape(trade.setup_label) + " · " + price(trade.setup_level)]);
    return `<div class="trade-detail-summary">
      <div><span>${title} · Simulated ${direction}</span><small>Signal at close ${signalDate}</small></div>
      <div><strong>Entry pending</strong><small>Return pending</small></div>
    </div>
    ${group("Timing", [
      ["Signal at close", signalDate],
      ["Entry status", result.history_stale || result.state?.entry_session_started ? "Awaiting updated daily data" : "Next trading session open"],
    ])}
    ${group("Estimated levels", [
      ["Estimated entry · signal close", priceLevel(trade.p_in, {fromEntry:false})],
      ["Initial stop", priceLevel(trade.stop)],
      ["Estimated target", trade.target == null ? "No fixed target" : priceLevel(trade.target)],
      ["Planned risk / share", (validRisk ? price(risk) : "—") + (ratio ? ` <small class="level-pct">${ratio} : 1 reward/risk</small>` : "")],
    ])}
    ${group("Trade plan", [
      ["Entry rule", "Next trading session open"],
      ["Exit rule", escape(swingExitLabel(result.exit, result.exit_name) || result.exit || "Default exit")],
    ])}
    ${context.length ? group("Signal context", context) : ""}
    <p class="trade-detail-note">Entry is still pending. Estimates use the signal close; the next opening price can change the trade levels. Returns and holding time begin after a simulated fill.</p>`;
  }
  const net = trade.pct == null ? "—" : `${trade.pct > 0 ? "+" : ""}${trade.pct}%`;
  const asOf = closed ? (trade.t_out ?? result.as_of) : result.as_of;
  return `<div class="trade-detail-summary">
    <div><span>${closed ? "Closed" : "Open"} · Simulated ${direction}${tradeGoalLabel(trade)}</span><small>${closed ? "Exited" : "As of"} ${date(asOf)}${result.history_stale && !closed ? " · Daily data is behind" : ""}</small></div>
    <div><strong data-return="${Math.sign(Number(trade.pct) || 0)}">${net}</strong><small>${closed ? "Net return after costs" : "Open return after costs"}</small></div>
  </div>
  <section aria-label="Trade price history">
    <div class="trade-price-heading"><h3>Price by session</h3><small class="trade-price-readout"></small></div>
    <div class="trade-price-chart" role="img" aria-label="Stock price by session with a dashed line at the entry price" hidden></div>
  </section>
  ${group("Timing", [
    ["Signal at close", trade.signal_date ? date(trade.signal_date) : "—"],
    ["Entry at open", date(trade.entry_date || trade.t_in)],
    ...(closed ? [["Exit date", date(trade.t_out)], ["Sessions held", trade.days ?? "—"], ["Exit reason", trade.reason || "Rule exit"]] : [["Sessions held", trade.days ?? "—"], ["Sessions until time exit", trade.sessions_left ?? "—"]]),
  ])}
  ${group("Price levels", [
    ["Entry", priceLevel(trade.p_in, {fromEntry: false})], [closed ? "Exit price" : "Latest close", priceLevel(trade.p_out)],
    ["Initial stop · risk", priceLevel(trade.stop)], ["Fixed target · potential", trade.target == null ? "None" : priceLevel(trade.target)],
  ])}
  ${result.saved ? group("Swing Lab simulation", [
    ["Shares", trade.quantity], ["Cost incl. fees", price(trade.debit)],
    ["Sale proceeds", price(trade.debit + trade.pnl)], ["Net P&L", price(trade.pnl)]
  ]) : ""}
  <p class="trade-detail-note">${closed ? "This completed trade includes estimated costs and the selected exit rule." : "The entry session counts toward time held. The exit rule can close the trade sooner."}</p>`;
}

function signalDetailsKeydown(event) {
  // Consume Enter before the newly focused dialog Close button can submit.
  if (event.key === "Enter") {
    event.preventDefault();
    event.stopPropagation();
    event.currentTarget.click();
  }
}

function showOpenSwingTrade(container, row, result, trade, chartData) {
  if (container.querySelector(".open-trade-dialog")) return;
  const dialog = document.createElement("dialog");
  dialog.className = "open-trade-dialog";
  dialog.classList.toggle("breadth-strategy", result.strat === BREADTH_STRATEGY);
  const closed = trade?.status === "CLOSED";
  const title = trade?.status === "SIGNAL" ? "Signal details" : closed ? "Historical trade details" : "Open trade details";
  dialog.setAttribute("aria-label", title);
  const syncTheme = () => { dialog.dataset.theme = document.documentElement.classList.contains("dark") ? "dark" : "light"; };
  syncTheme();
  document.addEventListener("marketlab:theme-change", syncTheme);
  dialog.innerHTML = `<header><div><h2>${title}</h2><div class="open-trade-context"></div></div>
    <form method="dialog"><button type="submit" autofocus>Close</button></form></header>
    ${renderOpenSwingTrade(result, trade)}`;
  dialog.querySelector(".open-trade-context").textContent = [result.sym, result.strat, swingExitLabel(result.exit, result.exit_name)].filter(Boolean).join(" · ");
  dialog.addEventListener("click", event => event.stopPropagation());
  dialog.addEventListener("keydown", event => {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      dialog.close();
    }
  });
  dialog.addEventListener("close", () => {
    document.removeEventListener("marketlab:theme-change", syncTheme);
    dialog.remove();
    // The chart's periodic refresh can replace the row while the dialog is open.
    const currentRow = row.isConnected ? row : container.querySelector('.open-trade-action[aria-haspopup="dialog"]');
    const target = currentRow || container.querySelector("#strategy-button");
    target?.focus({preventScroll: true});
  }, {once: true});
  container.append(dialog);
  dialog.showModal();
  if (trade?.status !== "SIGNAL") drawSwingTradePrice(dialog, result, trade, chartData);
}

function renderOpenRanked(host, stock, result, choose) {
  host.hidden = !stock;
  if (!stock) return;
  const ranks = result?.top_strategies;
  const opens = result?.open_strategies;
  const key = JSON.stringify([result?.sym, result?.as_of, result?.history_stale, ranks, opens, result?.note]);
  if (host.dataset.key === key) return;
  host.dataset.key = key;
  host.replaceChildren();
  const button = document.createElement("button");
  button.type = "button";
  button.disabled = true;
  host.append(button);
  if (!result) {
    button.textContent = "Checking open trades…";
    button.title = result?.note || "";
    return;
  }
  if (!Array.isArray(opens)) {
    button.textContent = result.note ? "Open trades unavailable · insufficient history" : "Open trades unavailable";
    button.title = result.note || "";
    return;
  }
  button.disabled = !opens.length;
  const count = opens.length === 1 ? "1 open simulated trade" : opens.length + " open simulated trades";
  button.textContent = opens.length ? "● " + count : "No open simulated trades";
  if (result.history_stale) button.textContent += " · Last data " + result.as_of;
  button.title = "Checks all strategies at the daily close on " + result.as_of;
  if (!opens.length) return;
  const picks = opens.filter(row => row.pick);
  const today = opens.filter(row => row.opened_today);
  const notice = document.createElement("span");
  notice.setAttribute("role", "status");
  notice.className = "open-notice";
  if (today.length) {
    notice.textContent = result.sym + " · " + today.length + " opened today";
    notice.title = today.map(row => row.strategy).join(", ");
  }
  host.append(notice);

  function strategyButton(row, prefix) {
    const action = document.createElement("button");
    action.type = "button";
    const score = row.avgR == null ? "" : " · " + (row.avgR > 0 ? "+" : "") + row.avgR + "R";
    action.textContent = prefix + row.strategy + score + (row.opened_today ? " · Today" : "");
    if (row.opened_today) action.className = "entered-today";
    action.classList.toggle("breadth-strategy", row.strategy === BREADTH_STRATEGY);
    action.title = row.entry_date ? "Entry " + row.entry_date + " · " + row.trades + " closed trades · " + (row.exit || "3R or 40 sessions") : button.title;
    action.onclick = () => {
      if (!choices.hidden) toggle();
      button.focus();
      choose(row);
    };
    return action;
  }
  const choices = document.createElement("div");
  choices.hidden = true;
  const summary = document.createElement("div");
  summary.className = "open-picks";
  for (const row of picks) {
    summary.append(strategyButton(row, "Pick " + row.pick + " · "));
  }
  // Fill unused slots by entry date without assigning a performance rank.
  const recent = opens.filter(row => !row.pick && row.entry_date)
    .sort((a, b) => b.entry_date.localeCompare(a.entry_date) || b.trades - a.trades ||
      a.strategy.localeCompare(b.strategy))
    .slice(0, Math.max(0, 2 - picks.length));
  for (const row of recent) {
    const action = strategyButton(row, "Recent · ");
    const date = new Date(row.entry_date + "T12:00:00+05:30").toLocaleDateString("en-IN", {
      timeZone: "Asia/Kolkata", day: "numeric", month: "short"
    });
    if (!row.opened_today) action.textContent += " · " + date;
    action.textContent += " · " + row.trades + " closed";
    action.classList.add("recent-entry");
    summary.append(action);
  }
  const note = document.createElement("div");
  note.className = "muted";
  note.textContent = (result.history_stale ? "Historical · " : "") +
    (picks.length ? "Picks ranked by average net R with 3+ closed trades." :
      "Each open strategy has fewer than 3 closed trades.") +
    (recent.length ? " Recent entries are unranked." : "") +
    " · Daily close " + result.as_of;
  if (!("pick" in opens[0])) note.textContent = "Restart Market Lab to load open strategy picks and entry dates.";
  host.append(summary, note, choices);
  function toggle() {
    choices.hidden = !choices.hidden;
    button.setAttribute("aria-expanded", String(!choices.hidden));
  }
  button.setAttribute("aria-expanded", "false");
  button.onclick = toggle;
  for (const row of opens) {
    const rank = ranks?.findIndex(item => item.strategy === row.strategy) ?? -1;
    const prefix = rank >= 0 ? "Top 5 #" + (rank + 1) + " · " : "";
    choices.append(strategyButton(row, prefix));
  }
}
