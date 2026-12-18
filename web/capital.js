// Keep the input mounted while chart data and the list of trades refresh.
function createCapitalCalculator(panel, reload) {
  const form = document.createElement("form");
  form.hidden = true;
  form.className = "capital";
  form.innerHTML = `
    <label for="capital-amount">Backtest · Starting amount (₹)</label>
    <span class="capital-row">
      <input id="capital-amount" inputmode="decimal" autocomplete="off" value="10000" maxlength="20">
      <button type="submit">Calculate</button>
    </span>
    <span class="capital-filters">
      <label>Entry year <select><option value="">All years</option></select></label>
      <label><input type="checkbox" checked> Compound</label>
    </span>
    <small class="capital-hint"></small>
    <output aria-live="polite"></output>
    <details>
      <summary>How this works</summary>
      A year includes only trades entered that year. Each year starts with your amount.
      Trades still open at year-end use that year's last available daily close.
      The trade list above always shows the full history.
      With compounding off, each trade has the same budget. If losses leave too little
      cash, the simulation adds only the shortfall. Profit excludes that extra money,
      and the percentage uses all money contributed.
      Each trade buys whole shares and keeps unused cash.
      Estimated buy and sell costs are reserved once per trade using its size, so results can
      differ from the percentages above. Pending signals are excluded.
    </details>
    <small>Historical simulation only. Past gains and losses do not predict future returns.</small>`;
  panel.append(form);
  const input = form.querySelector("#capital-amount"), output = form.querySelector("output");
  const year = form.querySelector("select"), compound = form.querySelector('[type="checkbox"]');
  const mode = () => compound.checked ? "compound" : "fixed";
  function hint() {
    form.querySelector(".capital-hint").textContent = compound.checked
      ? "Reinvest the balance after each trade."
      : "Same budget every trade. Losses may require extra cash.";
  }
  hint();
  year.onchange = compound.onchange = () => {
    hint();
    form.requestSubmit();
  };
  const rupees = new Intl.NumberFormat("en-IN", {style: "currency", currency: "INR"});
  const date = iso => new Date(iso + "T00:00:00Z").toLocaleDateString("en-GB",
    {day: "numeric", month: "short", year: "numeric", timeZone: "UTC"});
  const signed = n => (n > 0 ? "+" : "") + rupees.format(n);
  let amount = null;

  input.oninput = () => {
    amount = null;
    output.replaceChildren();
  };
  form.onsubmit = event => {
    event.preventDefault();
    const text = input.value.trim();
    const value = text.replace(/,/g, "");
    const valid = /^(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})(?:\.\d{1,2})?$/;
    if (!valid.test(text) || value.split(".")[0].length > 12 || Number(value) <= 0) {
      amount = null;
      output.textContent = "Enter a positive amount, e.g. 10,000 or 500.50 (up to 12 digits).";
      input.focus();
      return;
    }
    amount = value;
    output.textContent = "Replaying trades…";
    reload();
  };

  function show(chart) {
    form.hidden = !chart?.swing || !!(chart.note || chart.error);
    output.replaceChildren();
    if (form.hidden) return;
    const years = (chart.entry_years || []).map(String);
    const selected = year.value;
    if (year.dataset.years !== years.join(",")) {
      year.dataset.years = years.join(",");
      year.replaceChildren(new Option("All years", ""), ...years.map(y => new Option(y, y)));
      if (selected && !years.includes(selected)) year.add(new Option(selected + " · no data", selected));
      year.value = selected;
    }
    if (!amount) return;
    if (selected && !years.includes(selected)) {
      output.textContent = "No usable daily history for " + selected + ". Choose another year.";
      return;
    }
    const result = chart.capital;
    if (!result || result.initial !== Number(amount) || result.mode !== mode() ||
        String(result.year ?? "") !== selected) {
      output.textContent = "Calculation unavailable. Try Calculate again.";
      return;
    }
    const line = (text, cls) => {
      const node = document.createElement("span");
      node.textContent = text;
      if (cls) node.className = cls;
      output.append(node);
    };
    if (chart.as_of < chart.expected_daily && (!selected || selected >= chart.as_of.slice(0, 4))) {
      line("Daily history is behind. Check Data & Downloads.", "down");
    }
    if (!result.first_entry) {
      line(result.skipped ? "No entry was affordable after costs." :
        selected ? "No trades entered in " + selected + "." : "No filled trades through " + date(result.as_of) + ".");
      return;
    }
    line(date(result.first_entry) + " – " + date(result.as_of));
    if (result.added > 0) line("Extra cash needed " + rupees.format(result.added), "down");
    line("Ending value " + rupees.format(result.value), "capital-value");
    line("Net " + signed(result.pnl) + " (" + (result.return_pct > 0 ? "+" : "") + result.return_pct + "%)",
      result.pnl > 0 ? "up" : result.pnl < 0 ? "down" : "");
    if (result.open_pnl !== null) {
      line("Closed trades " + signed(result.closed_pnl));
      line("Open trade estimate " + signed(result.open_pnl));
    }
    if (result.skipped) line("Unaffordable entries skipped · " + result.skipped);
  }
  return {show, addTo(query) {
    if (!amount) return;
    query.set("capital", amount);
    query.set("mode", mode());
    if (year.value) query.set("year", year.value);
  }};
}
