(() => {
  const legacyKey = "sm_watch";
  const changeKey = "marketlab.stock-bookmarks.changed";
  const pendingPrefix = "marketlab.stock-bookmarks.pending.";
  const eventName = "marketlab:bookmarks-change";
  const isSymbol = value => typeof value === "string" && /^[A-Z0-9&_-]{1,30}$/.test(value);

  function legacyStocks() {
    try {
      const values = JSON.parse(localStorage.getItem(legacyKey));
      return Array.isArray(values) ? [...new Set(values.filter(isSymbol))] : [];
    } catch {
      return [];
    }
  }

  let stocks = legacyStocks();
  let statusMessage = "Loading saved bookmarks…";
  let requests = Promise.resolve();
  const list = () => stocks;

  async function request(body) {
    const response = await fetch("/api/stock-bookmarks", {
      cache: "no-store", signal: AbortSignal.timeout(8000),
      ...(body ? {method: "POST", headers: {"Content-Type": "application/json"},
                  body: JSON.stringify(body), keepalive: body.action === "set"} : {}),
    });
    if (response.status === 404) throw Error("Restart Market Lab to load saved bookmarks.");
    if (!response.ok) throw Error("Could not access saved bookmarks. Try opening Bookmarks again.");
    const {symbols} = await response.json();
    if (!Array.isArray(symbols) || !symbols.every(isSymbol)) throw Error("Could not read saved bookmarks.");
    return symbols;
  }

  function updatePage(next, error = "") {
    if (statusMessage === error && JSON.stringify(stocks) === JSON.stringify(next)) return;
    stocks = next;
    statusMessage = error;
    window.dispatchEvent(new Event(eventName));
  }

  function run(task, showError = false) {
    requests = requests.then(async () => {
      try {
        updatePage(await task());
      } catch (error) {
        const message = error.name === "TimeoutError" || error instanceof TypeError
          ? "Could not reach Market Lab. Try opening Bookmarks again." : error.message;
        updatePage(stocks, message);
        if (showError) window.marketLabUpdates?.notify(message, true);
      }
    });
    return requests;
  }

  function notifyTabs() {
    try { localStorage.setItem(changeKey, String(Math.random())); }
    catch {}
  }

  function pendingChanges() {
    const changes = [];
    try {
      for (let i = 0; i < localStorage.length; i++) {
        const key = localStorage.key(i);
        if (!key?.startsWith(pendingPrefix)) continue;
        const symbol = key.slice(pendingPrefix.length);
        const value = localStorage.getItem(key);
        if (isSymbol(symbol) && /^[01]:/.test(value)) changes.push({symbol, key, value});
      }
    } catch {}
    return changes;
  }

  async function syncPending() {
    let saved;
    for (const {symbol, key, value} of pendingChanges()) {
      if (localStorage.getItem(key) !== value) continue;
      saved = await request({action: "set", symbol, starred: value.startsWith("1:")});
      try { if (localStorage.getItem(key) === value) localStorage.removeItem(key); }
      catch {}
      notifyTabs();
    }
    return saved;
  }

  function retryPendingChanges() {
    return navigator.locks?.request(changeKey, syncPending) ?? syncPending();
  }

  function refresh(retryPending = true) {
    return run(async () => {
      const legacy = legacyStocks();
      let saved;
      if (legacy.length) {
        saved = await request({action: "import", symbols: legacy});
        try {
          localStorage.removeItem(legacyKey);
          notifyTabs();
        } catch {}
      }
      if (retryPending) saved = await retryPendingChanges() ?? saved;
      return saved ?? request(null);
    });
  }

  function save(symbol, starred) {
    if (!isSymbol(symbol)) return;
    // Persist the click before queuing the request so it can survive closing the app.
    try {
      localStorage.setItem(pendingPrefix + symbol, `${Number(starred)}:${Math.random()}`);
    } catch {
      return run(async () => {
        const saved = await request({action: "set", symbol, starred});
        notifyTabs();
        return saved;
      }, true);
    }
    return run(async () => {
      return await retryPendingChanges() ?? request(null);
    }, true);
  }

  function bindStar(button, symbol) {
    if (!button) return;
    button.hidden = !isSymbol(symbol);
    if (button.hidden) return;
    const starred = list().includes(symbol);
    button.textContent = starred ? "★" : "☆";
    button.setAttribute("aria-label", `Bookmark ${symbol}`);
    button.setAttribute("aria-pressed", String(starred));
    button.title = starred ? `Remove ${symbol} from Bookmarks` : `Add ${symbol} to Bookmarks`;
    button.onclick = () => save(symbol, !starred);
  }

  function onChange(listener) {
    window.addEventListener(eventName, listener);
  }

  window.addEventListener("storage", event => {
    if (event.key === changeKey) refresh(false);
    if (event.key === legacyKey && event.newValue) refresh();
  });
  window.addEventListener("focus", () => refresh());
  window.addEventListener("pageshow", event => { if (event.persisted) refresh(); });
  window.stockBookmarks = {list, bindStar, onChange};
  refresh();

  window.addEventListener("DOMContentLoaded", () => {
    const toggle = document.getElementById("stock-bookmarks-toggle");
    if (!toggle) return;
    const panel = document.getElementById("stock-bookmarks");
    const items = document.getElementById("stock-bookmark-list");
    const empty = document.getElementById("stock-bookmarks-empty");
    const status = document.getElementById("stock-bookmarks-status");
    const count = document.getElementById("stock-bookmark-count");

    toggle.onclick = () => {
      panel.hidden = !panel.hidden;
      toggle.setAttribute("aria-expanded", String(!panel.hidden));
      if (!panel.hidden) refresh();
    };

    function render() {
      const stocks = list();
      const restoreFocus = items.contains(document.activeElement);
      count.textContent = stocks.length ? ` (${stocks.length})` : "";
      empty.hidden = stocks.length > 0 || !!statusMessage;
      status.textContent = statusMessage;
      status.hidden = !statusMessage;
      items.replaceChildren(...stocks.map(symbol => {
        const row = document.createElement("li");
        const chart = document.createElement("a");
        chart.href = "/?" + new URLSearchParams({chart: symbol, tf: "1d"});
        chart.textContent = symbol;
        chart.onclick = event => {
          if (!window.showUpdatedChart || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
          event.preventDefault();
          window.showUpdatedChart(symbol, "1d");
        };
        const remove = document.createElement("button");
        remove.type = "button";
        remove.textContent = "★";
        remove.title = `Remove ${symbol} from Bookmarks`;
        remove.setAttribute("aria-label", remove.title);
        remove.onclick = () => save(symbol, false);
        row.append(chart, remove);
        return row;
      }));
      if (restoreFocus) (items.querySelector("a") || toggle).focus();
    }

    onChange(render);
    render();
  });
})();
