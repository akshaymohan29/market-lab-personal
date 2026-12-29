"use strict";
const $ = id => document.getElementById(id);
const price = new Intl.NumberFormat("en-IN", {style: "currency", currency: "INR"});
const money = value => value === null || value === undefined ? "—" : price.format(value);
const signed = value => value === null || value === undefined ? "—" : (value > 0 ? "+" : "") + money(value);
const numberFormat = new Intl.NumberFormat("en-IN");
const types = {unknown:"Unconfirmed", equity:"NSE equity", bse:"BSE equity", fund:"Fund / ETF", other:"Other"};
const rows = [], photos = new Set();
let planRow = null;
let busy = false, revision = 0;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function button(text, action, className) {
  const node = element("button", text, className);
  node.type = "button";
  node.onclick = action;
  return node;
}

function notice(id, text, error = false) {
  const node = $(id);
  node.textContent = text;
  node.classList.toggle("error", error);
}

function dirty() {
  revision++;
  $("verified").checked = false;
  $("results").hidden = true;
  notice("review-note", "");
}

function add(data = {}) {
  if (rows.length >= 100) throw Error("A snapshot can include up to 100 holdings.");
  rows.push({name:"", symbol:"", kind:"unknown", quantity:"", average:"", price:"", ...data});
}

function editor(row, key, label, inputMode) {
  const control = element("input");
  control.setAttribute("aria-label", label);
  control.value = row[key] ?? "";
  control.maxLength = key === "name" ? 100 : 30;
  if (inputMode) control.inputMode = inputMode;
  control.oninput = () => {
    row[key] = control.value;
    dirty();
  };
  return control;
}

function preview(row) {
  $("preview-title").textContent = row.name || "Holdings screenshot";
  const image = $("preview");
  const showPosition = () => {
    $("preview-line").style.top = `${100 * row.image_y}%`;
    $("preview-scroll").scrollTop = Math.max(0, image.clientHeight * row.image_y - 80);
  };
  image.onload = showPosition;
  image.src = row.photo;
  $("preview-dialog").showModal();
  showPosition();
}

function showPlan(row) {
  planRow = row;
  $("plan-title").textContent = "Plan for " + (row.symbol || row.name || "this holding");
  $("plan-date").value = row.plan?.date || "";
  $("plan-fill").value = row.plan?.fill || "";
  $("plan-stop").value = row.plan?.stop || "";
  $("plan-open").checked = !!row.plan?.at_open;
  $("plan-confirm").checked = !!row.plan?.confirmed;
  $("plan-dialog").showModal();
}

function refreshCount() {
  const expected = Number($("expected").value);
  $("review-count").textContent = expected
    ? `${rows.length} of ${expected} expected holdings${rows.length !== expected ? " · Check coverage" : ""}`
    : `${rows.length} imported holding${rows.length === 1 ? "" : "s"}`;
}

function renderRows() {
  $("review-form").hidden = rows.length === 0;
  refreshCount();
  const labels = Array.from(document.querySelectorAll(".edit thead th"), header => header.textContent);
  $("holdings").replaceChildren(...rows.map((row, i) => {
    const tr = element("tr");
    const td = (...nodes) => {
      const cell = element("td");
      cell.dataset.field = labels[tr.cells.length];
      cell.append(...nodes);
      tr.append(cell);
    };
    const name = [editor(row, "name", `Holding ${i + 1} name`)];
    if (row.photo) name.push(button("View source", () => preview(row), "source"));
    if (row.warnings?.length) name.push(element("small", row.warnings.join(" "), "error"));
    td(...name);
    td(editor(row, "symbol", `Holding ${i + 1} NSE ticker or BSE code`));
    const select = element("select");
    select.setAttribute("aria-label", `Holding ${i + 1} type`);
    select.append(...Object.entries(types).map(([value, text]) => new Option(text, value)));
    select.value = row.kind;
    select.onchange = () => { row.kind = select.value; dirty(); };
    td(select);
    td(editor(row, "quantity", `Holding ${i + 1} quantity`, "numeric"));
    td(editor(row, "average", `Holding ${i + 1} average buy price`, "decimal"));
    td(editor(row, "price", `Holding ${i + 1} screenshot price`, "decimal"));
    td(button(row.plan && Object.keys(row.plan).length ? "Edit plan" : "Add plan", () => showPlan(row)));
    const remove = button("×", () => {
      rows.splice(i, 1);
      dirty();
      renderRows();
    });
    remove.setAttribute("aria-label", `Remove holding ${i + 1}`);
    td(remove);
    return tr;
  }));
}

async function call(path, body, type, timeout) {
  const response = await fetch("/api/portfolio/" + path, {
    method:"POST", headers: {"Content-Type":type}, body, signal:AbortSignal.timeout(timeout)
  });
  if (response.status === 404) {
    const error = Error("The running Market Lab server needs a restart to load portfolio imports. Stop it in Terminal, start it again, and then retry.");
    error.name = "PortfolioServerOutdated";
    throw error;
  }
  const payload = await response.json();
  if (!response.ok) throw Error(payload.error || "Portfolio request failed.");
  return payload;
}

async function importScreens(files) {
  if (busy) return;
  busy = true;
  let read = 0;
  const issues = [];
  try {
    for (const [i, file] of [...files].entries()) {
      notice("import-note", `Reading screenshot ${i + 1} of ${files.length} on this Mac…`);
      try {
        if (file.size > 12 * 1024 * 1024 || !["image/png","image/jpeg"].includes(file.type))
          throw Error("Use a PNG or JPEG under 12 MB.");
        const data = await call("ocr", file, file.type, 100000);
        if (!data.rows.length) throw Error("No holdings rows found. Use a clearer crop, manual entry or CSV.");
        if (rows.length + data.rows.length > 100) throw Error("A snapshot can include up to 100 holdings.");
        const photo = URL.createObjectURL(file);
        photos.add(photo);
        for (const row of data.rows) add({...row, photo});
        if (data.expected_count && !$("expected").value) $("expected").value = data.expected_count;
        else if (data.expected_count && Number($("expected").value) !== data.expected_count)
          issues.push(`Screenshot ${i + 1} gives a different total holding count.`);
        read += data.rows.length;
        dirty();
        renderRows();
      } catch (err) {
        if (err.name === "PortfolioServerOutdated") {
          notice("import-note", err.message, true);
          return;
        }
        issues.push(`Screenshot ${i + 1}. ${err.message}`);
      }
    }
    notice("import-note", [read ? `${read} rows read. Verify tickers, prices and any overlapping rows.` : "", ...issues].filter(Boolean).join(" "), !!issues.length);
  } finally {
    busy = false;
    $("screens").value = "";
  }
}

function csvRows(text) {
  const result = [];
  let row = [], cell = "", quoted = false;
  for (let i = 0; i < text.length; i++) {
    const character = text[i];
    if (character === '"') {
      if (quoted && text[i + 1] === '"') { cell += '"'; i++; }
      else quoted = !quoted;
    } else if (!quoted && character === ",") { row.push(cell.trim()); cell = ""; }
    else if (!quoted && character === "\n") {
      row.push(cell.trim());
      if (row.some(Boolean)) result.push(row);
      row = [];
      cell = "";
    } else cell += character;
  }
  if (quoted) throw Error("The CSV has an unfinished quoted field.");
  row.push(cell.trim());
  if (row.some(Boolean)) result.push(row);
  return result;
}

async function importCsv(file) {
  if (busy || !file) return;
  try {
    if (file.size > 256000) throw Error("Use a holdings CSV under 256 KB.");
    const [header, ...data] = csvRows((await file.text()).replace(/^\uFEFF/, ""));
    const columns = (header || []).map(value => value.toLowerCase().replace(/[^a-z]/g, ""));
    if (!data.length || !columns.includes("quantity") || !columns.includes("average") ||
        !(columns.includes("name") || columns.includes("symbol")))
      throw Error("CSV needs quantity and average, plus name or symbol. See the CSV format.");
    if (data.length + rows.length > 100 || data.some(values => values.length !== columns.length))
      throw Error("Check that each CSV row matches the header and the total is at most 100 holdings.");
    for (const values of data) {
      const read = key => values[columns.indexOf(key)] ?? "";
      const kind = read("kind").toLowerCase();
      add({name:read("name"), symbol:read("symbol"), kind:Object.hasOwn(types, kind) ? kind : "unknown",
        quantity:read("quantity"), average:read("average"), price:read("price")});
    }
    if (!rows.length) throw Error("No rows found.");
    dirty();
    renderRows();
    notice("import-note", `${data.length} CSV rows imported. Check them before analysis.`);
  } catch (err) {
    notice("import-note", err.message, true);
  } finally {
    $("csv").value = "";
  }
}

function renderResults(data) {
  const marked = data.priced === data.rows.length;
  $("data-through").textContent =
    (data.source === "snapshot" ? "Valuation uses the entered snapshot prices." : "Valuation uses completed daily closes in the local cache.") +
    " Swing plan cutoff " + data.as_of + " IST.";
  const broker = $("broker-total").value.replace(/[₹,\s]/g, "");
  const delta = broker && data.value !== null && Number.isFinite(Number(broker))
    ? Math.round((data.value - Number(broker)) * 100) / 100 : null;
  const count = Number($("expected").value);
  const messages = [`${data.priced} of ${data.rows.length} holdings priced. Weights and return use priced holdings only.`];
  if (count && count !== data.rows.length) messages.push(`The snapshot expects ${count} rows and contains ${data.rows.length}.`);
  if (data.source === "snapshot" && delta !== null) messages.push(
    Math.abs(delta) <= .01 ? "Row values reconcile to your broker total." : `Row values differ from the broker total by ${signed(delta)}.`);
  $("coverage").textContent = messages.join(" ");
  const largest = [...data.rows].filter(row => row.weight !== null).sort((a, b) => b.weight - a.weight)[0];
  $("metrics").replaceChildren(...[
    [marked ? "Value of imported holdings" : "Value of priced holdings", money(data.value)],
    ["Cost of imported holdings", money(data.cost)],
    ["Unrealised P&L · priced positions", data.pnl === null ? "—" : `${signed(data.pnl)} (${data.return_pct}%)`],
    ["Largest priced position", largest ? `${largest.symbol || largest.name} · ${largest.weight}%` : "—"]
  ].map(([label, value]) => {
    const block = element("div", label);
    block.append(element("strong", value));
    return block;
  }));
  $("position-results").replaceChildren(...data.rows.map(row => {
    const tr = element("tr");
    const holding = element("td");
    if (row.symbol && row.kind !== "bse") {
      const link = element("a", `${row.name} · ${row.symbol}`);
      link.href = "/?" + new URLSearchParams({chart:row.symbol, tf:"1d"});
      link.target = "_blank";
      link.rel = "noopener";
      holding.append(link);
    } else holding.append(element("b", row.name));
    holding.append(element("small", `${numberFormat.format(row.quantity)} shares · avg ${money(row.average)}`));
    const value = element("td", money(row.value));
    if (row.price !== null) value.append(element("small",
      `${money(row.price)} per share · ${row.price_date || "snapshot date unknown"}`));
    else value.append(element("small", "Price unavailable for this valuation"));
    const result = row.review;
    const review = element("td");
    const accent = result.status === "Continue under plan" ? "continue" :
      result.status === "Exit condition met" ? "exit" : "review";
    review.append(element("span", result.status, "badge " + accent), element("small", result.note));
    if (result.through) review.append(element("small", `Through ${result.through} · stop ${money(result.stop)} · target ${money(result.target)}`));
    if (result.simulated_price !== undefined) review.append(element("small", `Simulated exit ${money(result.simulated_price)} before costs`));
    tr.append(holding, value, element("td", signed(row.pnl), row.pnl < 0 ? "loss" : row.pnl > 0 ? "gain" : ""),
      element("td", row.weight === null ? "—" : `${row.weight}%`), review);
    return tr;
  }));
  $("strategy-scroll").hidden = data.strategies.length === 0;
  $("comparison-note").textContent = data.strategies.length
    ? `Fixed 3R / 40-session exit. Trades are split on ${data.split}. Earlier trades closed before the split. Later trades entered on or after it. Average net R uses modelled costs. Fewer than 10 trades in either period gives limited evidence.`
    : "Confirm NSE equity tickers with enough cached daily history to see comparisons.";
  const stat = value => value.avg_r === null ? "0 · —" : `${value.trades} · ${value.avg_r}R avg`;
  $("strategy-results").replaceChildren(...data.strategies.map(row => {
    const tr = element("tr");
    const evidence = element("td", row.limited ? "Limited evidence" : "Historical sample");
    evidence.append(element("small", `Bars through ${row.through}`));
    tr.append(element("td", row.symbol), element("td", row.strategy),
      element("td", stat(row.earlier)), element("td", stat(row.later)), evidence);
    return tr;
  }));
  $("results").hidden = false;
  $("results").scrollIntoView({block:"start"});
}

$("screens").onchange = event => importScreens(event.target.files);
$("csv").onchange = event => importCsv(event.target.files[0]);
$("manual").onclick = () => {
  try {
    add();
    dirty();
    renderRows();
    $("holdings").lastElementChild.querySelector("input").focus();
  } catch (err) { notice("import-note", err.message, true); }
};
$("expected").oninput = () => { dirty(); refreshCount(); };
$("captured").onchange = dirty;
$("broker-total").oninput = dirty;
for (const control of document.querySelectorAll('[name="source"]')) control.onchange = dirty;
$("clear").onclick = () => {
  if (!confirm("Clear the imported holdings and screenshot previews?")) return;
  rows.length = 0;
  $("preview").removeAttribute("src");
  for (const photo of photos) URL.revokeObjectURL(photo);
  photos.clear();
  for (const id of ["expected", "captured", "broker-total"]) $(id).value = "";
  notice("import-note", "");
  dirty();
  renderRows();
};
$("plan-close").onclick = () => $("plan-dialog").close();
$("preview-close").onclick = () => $("preview-dialog").close();
$("plan-form").onsubmit = event => {
  event.preventDefault();
  planRow.plan = {date:$("plan-date").value, fill:$("plan-fill").value, stop:$("plan-stop").value,
    at_open:$("plan-open").checked, confirmed:$("plan-confirm").checked};
  $("plan-dialog").close();
  dirty();
  renderRows();
};
$("plan-remove").onclick = () => {
  delete planRow.plan;
  $("plan-dialog").close();
  dirty();
  renderRows();
};
$("review-form").onsubmit = async event => {
  event.preventDefault();
  if (busy) return;
  busy = true;
  const version = revision;
  $("analyse").disabled = true;
  notice("review-note", "Reviewing using local data…");
  try {
    const data = await call("analyse", JSON.stringify({rows, confirmed:$("verified").checked,
      source:new FormData(event.target).get("source"), captured:$("captured").value}), "application/json", 45000);
    if (version !== revision) return;
    renderResults(data);
    notice("review-note", "");
  } catch (err) {
    if (version === revision) notice("review-note", err.message, true);
  } finally {
    busy = false;
    $("analyse").disabled = false;
  }
};
