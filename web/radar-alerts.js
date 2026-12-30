// Shared by the stock rows and the notification panel. Use the scanner's
// completed simulations, never price ticks, sorted HTML or rounded trade P&L.
const RadarAlerts = (() => {
  const defaults = {scope: "all", setup: true, signal: true, history: true, risk: true, desktop: false};

  function warnings(row) {
    const result = [];
    const n = row.trades;
    if (n === 0) result.push({type: "history", label: "No history"});
    else if (n < 5) result.push({type: "history", label: "Limited history"});
    if (n > 0 && Number.isInteger(row.wins) && 4 * row.wins < n)
      result.push({type: "history", label: row.goal_pct ? "Goal hit rate below 25%" : "Win rate below 25%"});
    if (Number.isFinite(row.avgR) && row.avgR < 0)
      result.push({type: "risk", label: "Negative average"});
    return result;
  }

  function score(row) {
    if (!row.trades) return "No closed trades";
    if (row.exit === "breadth_atr" && !row.goal_pct) return "Original ATR simulation · Restart Market Lab for the 10% net goal";
    const outcome = row.goal_pct ? `earned ≥${row.goal_pct}% net` : "won";
    const count = Number.isInteger(row.wins)
      ? `${row.wins}/${row.trades} ${outcome} (${row.win}%)` : `${row.trades} closed trades`;
    const avg = row.avgR == null ? "score pending" : `${row.avgR > 0 ? "+" : ""}${row.avgR}R avg`;
    return count + " · " + avg;
  }

  function stopped(row) {
    return row.status === "CLOSED" && ["stop", "gap_stop"].includes(row.reason);
  }

  function current(live) {
    const rows = [];
    for (const book of [live.opportunities?.book, live.opportunities?.compound?.book]) {
      if (!book || book.as_of !== live.session) continue;
      const compound = book.mode === "compound";
      const changes = [...book.pending, ...Object.values(book.held).filter(p => p.opened === live.session),
                       ...book.exits.filter(p => p.closed === live.session)];
      for (const p of changes) {
        const event = p.closed ? "Exit" : p.opened ? "Entry" : "Queued";
        const label = "Paper " + event.toLowerCase();
        const type = p.closed && p.pnl < 0 ? "risk" : "signal";
        const detail = p.closed ? p.reason + " · ₹" + p.pnl + " net" : p.opened ?
          p.qty + " shares at ₹" + p.entry.toFixed(2) : "Next open · budget ₹" + p.budget;
        rows.push({sym:p.sym, strategy:compound ? "Swing · ₹3 lakh reinvestment" : "Swing · ₹1 lakh withdrawals", paper:true, time:live.time,
          session:live.session, detail, score:"Simulation only",
          flags:[{type,label,key:[compound ? "compound" : "paper",p.sym,event,live.session].join("|")}]});
      }
    }
    for (const row of [...live.signals, ...live.recent, ...live.forming, ...live.open]) {
      if (row.as_of !== live.session) continue;
      let flags = warnings(row);
      if (row.status === "CLOSED") {
        if (!stopped(row) || row.exit_date !== live.session) continue;
        flags = [{type: "risk", label: "Simulated stop hit", id: "stop-" + row.t_out}];
      } else if (row.status === "SIGNAL") {
        if (row.signal_date !== live.session) continue;
        flags.unshift({type: "signal", label: "Signal confirmed", id: "signal-" + row.signal_date});
      } else if (row.state === "FORMING") {
        flags.unshift({type: "setup", label: "Setup ready"});
      }
      if (!flags.length) continue;
      for (const flag of flags) flag.key = [row.sym, row.strategy, row.exit, flag.id || flag.label].join("|");
      const detail = stopped(row) ? `Exit ₹${row.p_out} · ${row.pct}% net`
        : row.state === "FORMING" ? `Watching ₹${row.trigger}${live.mkt_up ? "" : " · Market filter off"}`
        : row.status === "OPEN" ? "Open simulation" : "Awaiting next open";
      rows.push({sym: row.sym, strategy: row.strategy, exit: row.exit, session: live.session,
        time: live.time, detail: row.experimental ? "Experimental · " + detail : detail, score: score(row), flags});
    }
    return rows;
  }

  function filter(rows, prefs, context, stars) {
    const scope = prefs.scope === "watched" ? context.watched : prefs.scope === "stars" ? stars : null;
    return rows.filter(row => !scope || scope.includes(row.sym))
      .map(row => ({...row, flags: row.flags.filter(flag => prefs[flag.type])}))
      .filter(row => row.flags.length);
  }

  // Record all active conditions, even muted ones. Editing settings must not
  // manufacture a new event. A condition can reappear after a clear session.
  function advance(previous, live, context, prefs, stars) {
    if (!live || live.session !== context.expected_daily || previous?.time >= live.time) return null;
    const rows = current(live);
    const seen = new Set(previous?.session === live.session ? previous.seen : []);
    const before = new Set(previous?.active);
    const active = rows.flatMap(row => row.flags.map(flag => flag.key));
    const changes = previous ? filter(rows, prefs, context, stars)
      .filter(row => row.flags.some(flag => !before.has(flag.key) && !seen.has(flag.key))) : [];
    for (const key of active) seen.add(key);
    const snapshot = {time: live.time, session: live.session, seen: [...seen], active};
    const history = [...changes.map(row => ({...row, unread: true})), ...(previous?.history || [])].slice(0, 100);
    return {next: {...snapshot, history}, changes};
  }

  return {defaults, warnings, score, stopped, current, filter, advance};
})();
if (typeof module !== "undefined") module.exports = RadarAlerts;
