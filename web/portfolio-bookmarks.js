"use strict";
(() => {
  if ($("bookmarks")) return;
  const panel = element("section", undefined, "card bookmarks");
  panel.id = "bookmarks";
  panel.setAttribute("aria-labelledby", "bookmark-heading");
  panel.innerHTML = `
    <h2 id="bookmark-heading">Portfolio bookmarks</h2>
    <p>Save your holdings and plans on this Mac. Reopen a saved snapshot to review it again.</p>
    <div class="bookmark-grid">
      <form id="bookmark-save">
        <label for="bookmark-name">Bookmark name</label>
        <div class="actions"><input id="bookmark-name" required maxlength="80" placeholder="My portfolio" autocomplete="off">
          <button class="primary" type="submit">Save bookmark</button></div>
      </form>
      <div>
        <label for="bookmark-list">Saved portfolios</label>
        <div class="actions"><select id="bookmark-list"><option value="">Choose a bookmark</option></select>
          <button type="button" id="bookmark-load">Load</button>
          <button type="button" id="bookmark-delete">Delete</button></div>
      </div>
    </div>
    <p id="bookmark-note" class="notice" role="status"></p>`;
  document.querySelector(".heading").after(panel);

  let entries = [], working = false;
  const dateTime = new Intl.DateTimeFormat("en-IN", {dateStyle:"medium", timeStyle:"short", timeZone:"Asia/Kolkata"});
  const choice = $("bookmark-list");
  const name = $("bookmark-name");
  const show = (message, error) => notice("bookmark-note", message, error);
  const selectionChanged = () => document.dispatchEvent(new Event("portfolio:bookmark-selected"));
  choice.addEventListener("change", selectionChanged);

  async function request(payload) {
    const response = await fetch("/api/portfolio/bookmarks", {
      cache:"no-store", signal:AbortSignal.timeout(12000),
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
