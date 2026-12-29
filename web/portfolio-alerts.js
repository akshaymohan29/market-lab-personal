"use strict";
(() => {
  const choice = $("bookmark-list");
  const checkButton = $("portfolio-alert-check");
  const report = $("portfolio-alert-report");
  const highlight = $("portfolio-alert-new");
  const distance = $("portfolio-alert-distance");
  const day = new Intl.DateTimeFormat("en-IN", {dateStyle:"medium", timeZone:"Asia/Kolkata"});
  const clock = new Intl.DateTimeFormat("en-IN", {timeStyle:"short", timeZone:"Asia/Kolkata"});
  const labels = {exit:"Exit condition met", near:"Near your stop", review:"Review plan", data:"Data incomplete"};
  let selected = "", threshold = distance.value, previous = null, request = null;

  function row(alert) {
    const tr = element("tr");
    const holding = element("td");
    if (alert.symbol && alert.kind !== "review") {
      const link = element("a", alert.name);
      link.href = "/?" + new URLSearchParams({chart:alert.symbol, tf:"1d"});
      link.target = "_blank";
      link.rel = "noopener";
      holding.append(link);
    } else {
      holding.textContent = alert.name;
    }
    if (alert.symbol && alert.symbol !== alert.name) holding.append(element("small", alert.symbol));
    const status = element("td");
    status.append(element("span", labels[alert.kind], `badge ${alert.kind}`));
    if (alert.date) status.append(element("small", day.format(new Date(alert.date))));
    const evidence = element("td", alert.note);
    if (alert.kind === "near") {
      evidence.replaceChildren(element("strong", `${money(alert.distance)} per share above your stop (${alert.distance_pct}%)`),
        element("small", `Close ${money(alert.close)} · Stop ${money(alert.stop)} · About ${money(alert.risk_to_stop)} lower if all saved shares reach the stop, before fees or price gaps.`));
    }
    if (alert.kind === "exit") {
      evidence.append(element("small", `Simulated exit ${money(alert.simulated_price)} · Stop ${money(alert.stop)} · Target ${money(alert.target)}`));
    }
    tr.append(holding, status, evidence);
    return tr;
  }

  function updateNotice(alerts) {
    const active = alerts.filter(alert => alert.kind === "near" || alert.kind === "exit");
    const pairs = active.map(alert => [JSON.stringify([alert.kind, alert.symbol, alert.entry,
      alert.stop, alert.reason, alert.kind === "exit" ? alert.date : null]), alert]);
    const fresh = previous ? pairs.filter(([key]) => !previous.has(key)).map(([, alert]) => alert) : [];
    if (fresh.length) {
      $("portfolio-alert-table").open = true;
      highlight.textContent = fresh.length === 1
        ? `New alert · ${fresh[0].name} · ${labels[fresh[0].kind]}`
        : `${fresh.length} new stop or exit alerts. See the table below.`;
      highlight.hidden = false;
    } else if (!active.length) {
      highlight.hidden = true;
    }
    previous = new Set(pairs.map(([key]) => key));
  }

  function render(data) {
    const {counts, concentration, alerts} = data;
    $("portfolio-alert-coverage").textContent = [
      `Expected daily candle ${day.format(new Date(data.as_of))}`,
      `${data.priced} of ${data.holdings} holdings have that close`,
      `${counts.clear} plans active outside the ${data.near}% band`,
      counts.other ? `${counts.other} fund or other holdings outside swing-plan checks` : "",
      data.captured ? `Holdings snapshot ${day.format(new Date(data.captured))}` : "",
      `Bookmark saved ${day.format(new Date(data.saved_at))}`
    ].filter(Boolean).join(" · ");
    $("portfolio-alert-counts").replaceChildren(...Object.entries(labels).map(([kind, label]) => {
      const metric = element("div", label);
      metric.prepend(element("strong", counts[kind]));
      return metric;
    }));
    $("portfolio-alert-rows").replaceChildren(...alerts.map(row));
    const checks = $("portfolio-alert-table");
    checks.hidden = !alerts.length;
    $("portfolio-alert-summary").textContent = `Holding checks (${alerts.length})`;
    // Keep repeated plan reminders folded. Surface new actionable alerts immediately.
    if (!previous) checks.open = counts.exit + counts.near + counts.data > 0;
    $("portfolio-alert-empty").hidden = Boolean(alerts.length);
    let exposure = "";
    if (concentration) {
      const {largest, largest_weight, ten_pct_impact, sector, sector_weight, sector_coverage} = concentration;
      exposure = `Among holdings with a current daily close, ${largest} is the largest at ${largest_weight}%. ` +
        `A 10% fall in that holding alone would lower their total by ${money(ten_pct_impact)}.`;
      if (sector) exposure += ` Largest known sector is ${sector} at ${sector_weight}% of priced value. Sector data covers ${sector_coverage}% of priced value.`;
    }
    $("portfolio-alert-exposure").textContent = exposure;
    updateNotice(alerts);
    report.hidden = false;
    notice("portfolio-alert-status", `“${data.name}” checked ${clock.format(new Date(data.checked_at))} IST. The check repeats every minute while this page is visible.`);
  }

  async function check() {
    if (!selected || request) return;
    const pending = {};
    request = pending;
    checkButton.disabled = true;
    if (report.hidden) notice("portfolio-alert-status", "Checking the saved portfolio…");
    try {
      const query = new URLSearchParams({name:selected, near:threshold});
      const response = await fetch(`/api/portfolio/alerts?${query}`, {cache:"no-store", signal:AbortSignal.timeout(20000)});
      if (response.status === 404) throw Error("Restart the Market Lab server to load portfolio alerts, then reload this page.");
      const data = await response.json();
      if (!response.ok) throw Error(data.error || "Portfolio alerts could not be checked.");
      if (request === pending) render(data);
    } catch (err) {
      if (request !== pending) return;
      report.hidden = true;
      highlight.hidden = true;
      notice("portfolio-alert-status", err.message, true);
    } finally {
      if (request === pending) {
        request = null;
        checkButton.disabled = !selected;
      }
    }
  }

  function selectBookmark() {
    if (selected !== choice.value) {
      selected = choice.value;
      previous = null;
      report.hidden = true;
      highlight.hidden = true;
    }
    request = null;
    checkButton.disabled = !selected;
    if (selected) check();
    else notice("portfolio-alert-status", "Choose a saved portfolio above to check its plans.");
  }

  $("portfolio-alert-form").addEventListener("submit", event => {
    event.preventDefault();
    threshold = distance.value;
    check();
  });
  document.addEventListener("portfolio:bookmark-selected", selectBookmark);
  const checkVisible = () => { if (!document.hidden) check(); };
  document.addEventListener("visibilitychange", checkVisible);
  setInterval(checkVisible, 60000);
  selectBookmark();
})();
