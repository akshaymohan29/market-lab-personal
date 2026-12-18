/* Shared refresh notifications and live chart freshness for all dashboard sections. */
(() => {
  if (window.marketLabUpdates) return;
  const page = window.document;
  let epoch = null;
  let lastSequence = null;
  let polling = false;
  let market = null;
  const openedAt = Date.now() - 2000;

  function clock(value) {
    if (!value) return "unavailable";
    return new Date(value).toLocaleString("en-IN", {
      timeZone: "Asia/Kolkata", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit"
    }) + " IST";
  }

  function age(seconds) {
    if (seconds < 60) return `${Math.max(0, seconds)} seconds`;
    return `${Math.floor(seconds / 60)} minutes ${seconds % 60} seconds`;
  }

  function notify(message, warning = false, selection = null) {
    if (!page.body) return;
    let host = page.getElementById("marketlab-notifications");
    if (!host) {
      const style = page.createElement("style");
      style.textContent = `#marketlab-notifications{position:fixed;right:18px;bottom:18px;z-index:10000;display:grid;gap:8px;max-width:min(440px,calc(100vw - 36px));font:13px/1.5 Inter,system-ui,sans-serif}
        #marketlab-notifications .update-note{background:#fff;color:#141a26;padding:12px 14px;border:1px solid #b9d8c4;border-left:4px solid #22834d;border-radius:8px;box-shadow:0 8px 30px #0002}
        #marketlab-notifications .update-note.warning{border-color:#e8cb91;border-left-color:#b77913}
        #marketlab-notifications button{background:#fff;border:1px solid #d9dee6;border-radius:5px;padding:4px 8px;color:#2563eb;cursor:pointer;font:inherit;margin-top:6px}
        #marketlab-notifications .dismiss{float:right;margin:0 0 4px 10px;color:#6b7385}`;
      page.head.append(style);
      host = page.createElement("div");
      host.id = "marketlab-notifications";
      host.setAttribute("aria-live", "polite");
      page.body.append(host);
    }
    const note = page.createElement("div");
    note.className = "update-note" + (warning ? " warning" : "");
    note.setAttribute("role", "status");
    const dismiss = page.createElement("button");
    dismiss.className = "dismiss";
    dismiss.textContent = "×";
    dismiss.setAttribute("aria-label", "Dismiss notification");
    dismiss.onclick = () => note.remove();
    const text = page.createElement("div");
    text.textContent = message;
    note.append(dismiss, text);
    if (selection) {
      const view = page.createElement("button");
      view.textContent = selection.action ? selection.label : "View updated chart";
      view.onclick = () => {
        if (selection.action) selection.action();
        else if (window.showUpdatedChart) window.showUpdatedChart(selection.sym, selection.tf);
        else location.href = "/?chart=" + encodeURIComponent(selection.sym) + "&tf=" + encodeURIComponent(selection.tf);
        note.remove();
      };
      note.append(view);
    }
    host.append(note);
    while (host.children.length > 3) host.firstElementChild.remove();
    setTimeout(() => note.remove(), warning ? 18000 : 12000);
  }

  function consume(snapshot) {
    market = snapshot.market;
    const updates = snapshot.updates || [];
    if (epoch !== snapshot.started_at || lastSequence === null) {
      epoch = snapshot.started_at;
      lastSequence = updates.filter(item => Date.parse(item.at) < openedAt).at(-1)?.id || 0;
    }
    for (const item of updates) {
      if (item.id <= lastSequence) continue;
      lastSequence = item.id;
      const f = item.freshness || {};
      const when = f.quote_time ? "Latest price " + clock(f.quote_time) : "Completed candles through " + clock(f.completed_through);
      const message = item.state === "error" ? `${item.sym} download failed. ${item.error || "Try again from Data & Downloads."}`
        : item.state === "stale" ? `${item.sym} ${item.tf} refreshed with delayed data. ${when}.`
        : `${item.sym} ${item.tf} downloaded. ${when}.`;
      notify(message, item.state !== "complete", item.state === "error" ? null : item);
      page.dispatchEvent(new CustomEvent("marketlab:data-updated", {detail: item}));
    }
  }

  async function poll() {
    if (polling) return;
    polling = true;
    try {
      const response = await fetch("/api/data/updates", {cache: "no-store", signal: AbortSignal.timeout(5000)});
      if (response.ok) consume(await response.json());
    } catch (e) {
      // Each chart shows its own request failure while polling retries quietly.
    } finally { polling = false; }
  }

  function status(data) {
    const f = data?.freshness;
    if (!f) return "Chart freshness unavailable";
    const parts = ["Downloaded " + clock(f.updated_at)];
    const active = market ? market.status === "open" : f.market === "open";
    let delayed = f.status === "stale";
    if (active) {
      if (f.quote_time) {
        const seconds = Math.max(0, Math.floor((Date.now() - Date.parse(f.quote_time)) / 1000));
        delayed ||= seconds > (f.live_target_seconds || 120);
        parts.push(`Latest price ${clock(f.quote_time)} (${age(seconds)} behind)`);
      } else parts.push("Latest price time unavailable");
      parts.push("Target delay ≤ 2 minutes");
    } else parts.push("Market closed");
    parts.push("Complete candles through " + clock(f.completed_through));
    if (delayed) parts.unshift("DELAYED DATA");
    return parts.join(" · ");
  }

  window.marketLabUpdates = {poll, consume, notify, status};
  window.createChartUpdates = options => {
    let busy = false;
    let pending = false;
    let warningKey = "";
    let retryKey = "";
    async function reload() {
      if (!options.isVisible() || page.hidden) return;
      if (busy) { pending = true; return; }
      busy = true;
      try { await options.reload(); }
      catch (e) { failed(e.message); }
      finally {
        busy = false;
        if (pending) { pending = false; reload(); }
      }
    }
    function accept(data) {
      options.onStatus(status(data));
      retryKey = "";
      if (data.freshness?.status === "stale") {
        const key = data.sym + data.tf;
        if (warningKey !== key) notify(`${data.sym} is showing delayed candles. ${status(data)}`, true);
        warningKey = key;
      } else warningKey = "";
    }
    function failed(message) {
      const selection = options.getSelection();
      const key = selection.sym + selection.tf;
      options.onStatus("Update failed · " + message + " · Retrying automatically during market hours.");
      if (retryKey !== key) notify(`${selection.sym} chart could not update. ${message}`, true);
      retryKey = key;
    }
    function check() {
      if (!options.isVisible()) return;
      const data = options.getData();
      if (data) options.onStatus(status(data));
      if ((market?.status || data?.freshness?.market) === "open") reload();
    }
    async function requestRefresh() {
      const selection = options.getSelection();
      options.onStatus("Downloading the latest candles for " + selection.sym + "…");
      try {
        const response = await fetch("/api/data/refresh", {
          method: "POST", headers: {"Content-Type": "application/json"},
          body: JSON.stringify(selection), signal: AbortSignal.timeout(10000)
        });
        const result = await response.json();
        if (!response.ok) throw Error(result.error || "Refresh could not start");
        notify(`${selection.sym} ${selection.tf} download started. The chart will update when it finishes.`);
      } catch (e) { failed(e.message); }
    }
    page.addEventListener("marketlab:data-updated", event => {
      const item = event.detail;
      const selection = options.getSelection();
      if (item.sym === selection.sym && item.tf === selection.tf && item.state !== "error") reload();
    });
    page.addEventListener("visibilitychange", () => { if (!page.hidden) check(); });
    setInterval(check, 60000);
    return {accept, failed, check, requestRefresh};
  };
  poll();
  setInterval(poll, 3000);
})();
