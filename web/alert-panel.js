// One local inbox per browser origin. The Swing Lab supplies its existing scans.
(() => {
  const $ = id => document.getElementById(id);
  const panel = $("radar-panel");
  const settingsKey = "marketlab.radar.settings.v1", inboxKey = "marketlab.radar.inbox.v1";
  const boxes = [...panel.querySelectorAll("input")];
  const desktop = panel.querySelector('[name="desktop"]');
  const clock = seconds => new Date(seconds * 1000).toLocaleString("en-IN", {
    timeZone:"Asia/Kolkata", day:"numeric", month:"short", year:"numeric", hour:"2-digit", minute:"2-digit"
  }) + " IST";
  let temporary = false, live = null, context = {}, historyView = false;
  function read(key, fallback) {
    if (temporary) return fallback;
    try { return JSON.parse(localStorage.getItem(key)) ?? fallback; }
    catch { return fallback; }
  }
  function write(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); }
    catch {
      temporary = true;
      $("radar-storage").textContent = "Browser storage unavailable. Changes last only in this tab.";
    }
  }
  let prefs = {...RadarAlerts.defaults, ...read(settingsKey, {})};
  let inbox = read(inboxKey, null);
  const stars = () => window.stockBookmarks.list();
  const permission = () => window.Notification?.permission;

  // Serialize tabs so a scan sends only one desktop notification and read
  // actions cannot overwrite newer alerts from another tab.
  function updateInbox(change) {
    const run = () => {
      inbox = read(inboxKey, inbox);
      const result = change(inbox);
      if (!result) return;
      inbox = result.next;
      write(inboxKey, inbox);
      render();
      if (result.changes?.length) notify(result.changes);
    };
    if (navigator.locks) return navigator.locks.request(inboxKey, run);
    run();
  }

  function markRead(item) {
    updateInbox(prev => {
      if (!prev) return null;
      const history = prev.history.map(row => {
        if (!item || (row.sym === item.sym && row.strategy === item.strategy && row.time === item.time))
          return {...row, unread: false};
        return row;
      });
      return {next: {...prev, history}};
    });
  }

  function open(history = false) {
    historyView = history;
    $("radar-search").value = "";
    if (!panel.open) panel.showModal();
    render();
    $("radar-items").scrollTop = 0;
  }

  function notify(rows) {
    const row = rows[0];
    const text = rows.length === 1
      ? `${row.sym} · ${row.strategy} · ${row.flags.map(f => f.label).join(" · ")} · ${row.score}`
      : `${rows.length} new radar alerts · ${[...new Set(rows.map(r => r.sym))].slice(0, 3).join(", ")}${rows.length > 3 ? "…" : ""}`;
    const warning = rows.some(r => r.flags.some(f => f.type === "risk" || f.type === "history"));
    window.marketLabUpdates.notify(text, warning, {label:"View alerts", action:() => open(true)});
    if (!prefs.desktop || permission() !== "granted") return;
    try {
      const note = new Notification("Market Lab · " + row.session, {body:text, tag:"radar-" + row.time});
      note.onclick = () => { window.focus(); open(true); note.close(); };
      note.onerror = desktopFailed;
    } catch { desktopFailed(); }
  }

  function desktopFailed() {
    prefs.desktop = false;
    write(settingsKey, prefs);
    desktop.checked = false;
    $("radar-permission").textContent = "Could not show desktop alerts. In-app alerts still work.";
  }

  function entry(item) {
    const button = document.createElement("button");
    button.className = "alert-entry" + (item.unread ? " unread" : "");
    button.disabled = !window.labShow;
    button.dataset.kind = item.flags.at(-1).type;
    button.title = "Open this strategy on the daily chart";
    const append = (tag, text) => {
      const node = document.createElement(tag);
      node.textContent = text;
      button.append(node);
    };
    append("b", item.sym + " · " + item.strategy);
    append("span", item.flags.map(f => f.label).join(" · "));
    append("small", item.detail + " · " + item.score);
    if (historyView) append("small", "Session " + item.session + " · Scanned " + clock(item.time));
    button.onclick = () => {
      if (item.unread) markRead(item);
      panel.close();
      if (item.paper) window.openChart(item.sym, "1d");
      else window.labShow(item.sym, item.strategy, "1d", item.exit);
    };
    return button;
  }

  function render() {
    const history = inbox?.history || [];
    const unread = history.filter(item => item.unread).length;
    $("radar-count").hidden = !unread;
    $("radar-count").textContent = String(unread);
    $("radar-bell").setAttribute("aria-label", `Radar alerts, ${unread} unread`);
    if (!panel.open) return;
    const stale = live && live.session !== context.expected_daily;
    $("radar-time").textContent = !live ? "Waiting for the first daily scan…"
      : stale ? `Alerts paused · latest scan covers ${live.session}, waiting for ${context.expected_daily}`
      : `Daily session ${live.session} · Scanned ${clock(live.time)}`;
    $("radar-scope").value = prefs.scope;
    for (const box of boxes) box.checked = prefs[box.name];
    const status = permission();
    desktop.disabled = !status || status === "denied";
    desktop.checked = prefs.desktop && status === "granted";
    $("radar-permission").textContent = !status ? "Unavailable in this browser. In-app alerts still work."
      : status === "denied" ? "Blocked by your browser. Allow notifications in site settings."
      : "Keep the dashboard open. New alerts are grouped by scan.";
    const list = prefs.scope === "stars" ? stars() : context.watched || [];
    $("radar-scope-note").textContent = (prefs.scope === "all" ? "" : list.length + " selected. ") +
      (context.mode === "watched" ? "The radar scans only your Data & Downloads list." : "These settings leave the radar lists unchanged.");

    const rows = live && !stale ? RadarAlerts.filter(RadarAlerts.current(live), prefs, context, stars()) : [];
    $("radar-current").textContent = "Current · " + rows.length;
    $("radar-history").textContent = "History" + (unread ? " · " + unread : "");
    $("radar-current").setAttribute("aria-pressed", String(!historyView));
    $("radar-history").setAttribute("aria-pressed", String(historyView));
    $("radar-read").hidden = !historyView || !unread;
    $("radar-help").textContent = historyView ? "Last 100 alerts delivered in this browser. Select one to open its chart."
      : "Matches from the latest daily scan. Select a stock to see the strategy and its simulated trades.";
    const search = $("radar-search").value.trim().toUpperCase();
    const items = (historyView ? history : rows)
      .filter(item => (item.sym + " " + item.strategy).toUpperCase().includes(search));
    $("radar-items").replaceChildren(...items.map(entry));
    if (!items.length) $("radar-items").textContent = search ? "No matches for this search." : historyView
      ? "The first scan sets a starting point. New alerts will appear here when conditions change."
      : !live || stale ? "Waiting for a current scan." : "No matches for these settings.";
  }

  $("radar-bell").onclick = () => open(!!inbox?.history.some(item => item.unread));
  $("radar-search").oninput = () => { render(); $("radar-items").scrollTop = 0; };
  $("radar-current").onclick = () => open(false);
  $("radar-history").onclick = () => open(true);
  $("radar-read").onclick = () => markRead();
  $("radar-close").onclick = () => panel.close();
  $("radar-manage").onclick = () => { panel.close(); window.showDataPanel(); };
  $("radar-scope").onchange = event => {
    prefs.scope = event.target.value;
    write(settingsKey, prefs);
    render();
  };
  for (const box of boxes) box.onchange = async () => {
    if (box === desktop && box.checked) {
      try { box.checked = (await Notification.requestPermission()) === "granted"; }
      catch { desktopFailed(); return; }
    }
    prefs[box.name] = box.checked;
    write(settingsKey, prefs);
    render();
  };
  window.addEventListener("storage", event => {
    if (event.key === inboxKey) inbox = read(inboxKey, null);
    else if (event.key === settingsKey) prefs = {...RadarAlerts.defaults, ...read(settingsKey, {})};
    else return;
    render();
  });
  window.stockBookmarks.onChange(render);
  window.marketLabRadar = {
    open: () => $("radar-bell").click(),
    consume(scan, info) {
      if (!info || (live && scan && scan.time < live.time)) return;
      if (scan?.time === live?.time && JSON.stringify(info) === JSON.stringify(context)) return;
      live = scan;
      context = info;
      render();
      if (scan) updateInbox(prev => RadarAlerts.advance(prev, scan, info, prefs, stars()));
    }
  };
  render();
})();
