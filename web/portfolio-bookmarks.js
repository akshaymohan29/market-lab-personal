"use strict";
(() => {
  if ($("bookmarks")) return;
  const panel = element("section", undefined, "card bookmarks");
  panel.id = "bookmarks";
  panel.setAttribute("aria-labelledby", "bookmark-heading");
  panel.innerHTML = `
    <h2 id="bookmark-heading">Portfolio bookmarks</h2>
    <p>View a saved portfolio on this Mac. Use Load to edit holdings or add a plan.</p>
    <div class="bookmark-grid">
      <form id="bookmark-save">
        <label for="bookmark-name">Bookmark name</label>
        <div class="actions"><input id="bookmark-name" required maxlength="80" placeholder="My portfolio" autocomplete="off">
          <button class="primary" type="submit">Save bookmark</button></div>
      </form>
      <div>
        <label for="bookmark-list">Saved portfolios</label>
        <div class="actions bookmark-choices"><select id="bookmark-list"><option value="">Choose a bookmark</option></select>
          <button type="button" id="bookmark-view" class="primary" aria-controls="saved-holdings">View holdings</button>
          <button type="button" id="bookmark-load">Load</button>
          <button type="button" id="bookmark-delete">Delete</button></div>
      </div>
    </div>
    <p id="bookmark-note" class="notice" role="status"></p>
    <section id="saved-holdings" aria-labelledby="saved-title" hidden>
      <header class="section-title">
        <div><h2 id="saved-title"></h2><p id="saved-through"></p></div>
        <div class="actions" role="group" aria-label="Saved holdings valuation">
          <button type="button" id="saved-snapshot">Saved prices</button>
          <button type="button" id="saved-daily">Latest close</button>
          <button type="button" id="saved-close">Hide</button>
        </div>
      </header>
      <div id="saved-metrics" class="metrics"></div>
      <p id="saved-coverage" class="notice"></p>
      <div class="table-scroll">
        <table><thead><tr><th>Holding</th><th>Value</th><th>Unrealised P&amp;L</th><th>Weight</th></tr></thead>
        <tbody id="saved-positions"></tbody></table>
      </div>
    </section>`;
  document.querySelector(".heading").after(panel);

  let entries = [], working = false;
  const dateTime = new Intl.DateTimeFormat("en-IN", {dateStyle:"medium", timeStyle:"short", timeZone:"Asia/Kolkata"});
  const choice = $("bookmark-list");
  const name = $("bookmark-name");
  const show = (message, error) => notice("bookmark-note", message, error);
  const overview = $("saved-holdings");
  const selectionChanged = () => {
    overview.hidden = true;
    document.dispatchEvent(new Event("portfolio:bookmark-selected"));
  };
  choice.addEventListener("change", selectionChanged);

  async function request(payload) {
    const response = await fetch("/api/portfolio/bookmarks", {
      cache:"no-store", signal:AbortSignal.timeout(payload?.exchange_closes ? 30000 : 12000),
      ...(payload ? {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(payload)} : {})
    });
    if (response.status === 404)
      throw Error("Restart the Market Lab server to load bookmarks, then reload this page.");
    const data = await response.json();
    if (!response.ok) throw Error(data.error || "Portfolio bookmark request failed.");
    return data;
  }

  async function list(selected) {
    const status = await request();
    entries = status.bookmarks;
    choice.replaceChildren(new Option(entries.length ? "Choose a bookmark" : "No saved portfolios", ""),
      ...entries.map(item => new Option(
        `${item.name} · ${item.holdings} holdings · ${dateTime.format(new Date(item.saved_at))} IST`, item.name)));
    choice.value = entries.some(item => item.name === selected) ? selected : (entries.length === 1 ? entries[0].name : "");
    selectionChanged();
  }

  async function perform(action) {
    if (working || busy) return;
    working = true;
    const controls = [...panel.querySelectorAll("button")];
    controls.forEach(node => { node.disabled = true; });
    try { await action(); }
    catch (err) { show(err.message, true); }
    finally {
      working = false;
      controls.forEach(node => { node.disabled = false; });
    }
  }

  function viewHoldings(source) {
    return perform(async () => {
      const selected = choice.value;
      if (!selected) { show("Choose a saved portfolio to view.", true); return; }
      const refresh = source === "daily";
      show(refresh ? "Checking public exchange closing files…" : "Reading saved holdings…");
      const data = await request({action:"view", name:selected, source, exchange_closes:refresh});
      show("");
      if (choice.value !== selected) return;
      const daily = data.source === "daily";
      const partial = data.priced !== data.rows.length;
      $("saved-title").textContent = data.name;
      $("saved-through").textContent = daily
        ? `Completed session · ${data.as_of}`
        : `Saved prices · ${data.captured || "Snapshot date unknown"}`;
      $("saved-daily").setAttribute("aria-pressed", String(daily));
      $("saved-snapshot").setAttribute("aria-pressed", String(!daily));
      const gainers = data.rows.filter(row => row.pnl > 0).length;
      const losers = data.rows.filter(row => row.pnl < 0).length;
      const tone = value => value > 0 ? "gain" : value < 0 ? "loss" : "";
      const percent = value => value == null ? "—" : `${value > 0 ? "+" : ""}${value.toFixed(2)}%`;
      $("saved-metrics").replaceChildren(...[
        [partial ? "Value of priced holdings" : "Portfolio value", money(data.value)],
        ["Total invested", money(data.cost)],
        [partial ? "P&L of priced holdings" : "Unrealised P&L", signed(data.pnl), tone(data.pnl)],
        ["Return on priced holdings", percent(data.return_pct), tone(data.pnl)]
      ].map(([label, value, color]) => {
        const item = element("div", label);
        item.append(element("strong", value, color));
        return item;
      }));
      const notes = [`${data.priced} of ${data.rows.length} priced`, `${gainers} in profit`, `${losers} in loss`];
      if (data.missing_exchanges?.length)
        notes.push(`${data.missing_exchanges.join(" and ")} file unavailable. Using same-day local closes where available.`);
      if (partial) notes.push("Missing prices are excluded from value, P&L, return and weights.");
      if (data.expected && data.expected !== data.rows.length) notes.push(`Expected ${data.expected} holdings.`);
      if (!daily && data.broker_total && Math.abs(data.value - Number(data.broker_total)) > .01)
        notes.push("Check the difference from your broker total.");
      $("saved-coverage").textContent = notes.join(" · ");
      const byValue = [...data.rows].sort((a, b) => (b.value ?? -1) - (a.value ?? -1));
      $("saved-positions").replaceChildren(...byValue.map(row => {
        const tr = element("tr");
        const nameCell = element("td");
        const chart = row.symbol && row.kind !== "bse";
        const title = element(chart ? "a" : "b", row.name);
        if (chart) {
          title.href = "/?" + new URLSearchParams({chart:row.symbol, tf:"1d"});
          title.target = "_blank";
          title.rel = "noopener";
        }
        nameCell.append(title, element("small", `${numberFormat.format(row.quantity)} × ${money(row.average)} avg`));
        const value = element("td", money(row.value));
        const origin = daily ? (row.price_source === "daily" ? "local" : row.price_source) : "each";
        value.append(element("small", row.price === null ? "Unavailable" : `${money(row.price)} ${origin}`));
        if (daily && row.saved_price != null && row.saved_price !== row.price)
          value.append(element("small", `Saved ${money(row.saved_price)}`, "saved-reference"));
        const pnl = element("td", signed(row.pnl), tone(row.pnl));
        if (row.pnl !== null) pnl.append(element("small", percent(row.pnl * 100 / row.cost)));
        const weight = element("td", row.weight === null ? "—" : `${row.weight}%`);
        tr.append(nameCell, value, pnl, weight);
        return tr;
      }));
      overview.hidden = false;
    });
  }
  $("bookmark-view").onclick = () => viewHoldings();
  $("saved-daily").onclick = () => viewHoldings("daily");
  $("saved-snapshot").onclick = () => viewHoldings("snapshot");
  $("saved-close").onclick = () => { overview.hidden = true; };

  $("bookmark-save").onsubmit = event => {
    event.preventDefault();
    perform(async () => {
      if (!rows.length) { show("Add a holding before saving a bookmark.", true); return; }
      const label = name.value.trim();
      const existing = entries.find(item => item.name.toLowerCase() === label.toLowerCase());
      if (existing && !confirm(`Replace “${existing.name}” with the holdings on screen?`)) return;
      const saved = await request({action:"save", name:label, replace:!!existing,
        rows:rows.map(({name, symbol, kind, quantity, average, price, plan, warnings}) =>
          ({name, symbol, kind, quantity, average, price, plan, warnings})),
        source:new FormData($("review-form")).get("source"),
        captured:$("captured").value, expected:Number($("expected").value) || null,
        broker_total:$("broker-total").value.trim()
      });
      name.value = saved.name;
      show(`Saved “${saved.name}”. Your screenshot previews are available in this tab.`);
      await list(saved.name);
    });
  };

  $("bookmark-load").onclick = () => perform(async () => {
    const selected = choice.value;
    if (!selected) { show("Choose a saved portfolio to load.", true); return; }
    if (rows.length && !confirm("Replace the holdings on screen with this bookmark? Save any edits you want to keep first.")) return;
    const before = revision;
    const saved = await request({action:"load", name:selected});
    if (revision !== before || busy) {
      show("The holdings changed while loading. Save any edits, then try Load again.", true);
      return;
    }
    rows.splice(0, rows.length, ...saved.rows);
    overview.hidden = true;
    $("preview").removeAttribute("src");
    for (const photo of photos) URL.revokeObjectURL(photo);
    photos.clear();
    $("expected").value = saved.expected ?? "";
    $("captured").value = saved.captured ?? "";
    $("broker-total").value = saved.broker_total ?? "";
    for (const control of document.querySelectorAll('[name="source"]')) control.checked = control.value === saved.source;
    name.value = saved.name;
    notice("import-note", "");
    dirty();
    renderRows();
    show(`Loaded “${saved.name}”. Check whether the quantities still match your account.`);
  });

  $("bookmark-delete").onclick = () => perform(async () => {
    const selected = choice.value;
    if (!selected) { show("Choose a saved portfolio to delete.", true); return; }
    if (!confirm(`Delete the saved bookmark “${selected}”?`)) return;
    await request({action:"delete", name:selected});
    if (name.value === selected) name.value = "";
    await list();
    show(`Deleted “${selected}”.`);
  });
  list().catch(err => show(err.message, true));
})();
