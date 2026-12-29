"use strict";
(() => {
  try { document.documentElement.classList.toggle("dark", localStorage.getItem("ml-theme") === "dark"); } catch {}
  const $ = id => document.getElementById(id);
  const day = new Intl.DateTimeFormat("en-IN", {month:"short", day:"numeric", timeZone:"Asia/Kolkata"});
  const time = new Intl.DateTimeFormat("en-IN", {hour:"numeric", minute:"2-digit", hour12:true, timeZone:"Asia/Kolkata"});
  const date = stamp => day.format(new Date(stamp));
  const stamp = value => date(value) + " · " + time.format(new Date(value));
  const money = value => value.toLocaleString("en-IN", {minimumFractionDigits:2, maximumFractionDigits:2});
  let snapshot, run;

  function el(tag, cls, label) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (label != null) node.textContent = label;
    return node;
  }

  function external(text, url) {
    const a = el("a", "story", text);
    if (typeof url === "string" && /^https:\/\//i.test(url)) {
      a.href = url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
    }
    return a;
  }

  const checks = {
    "New orders": "Compare the order value with annual sales. Check the delivery period, customer and conditions.",
    "Production start": "Check how much capacity actually came online and when it can generate sales.",
    "Expansion": "Check commissioning dates, funding and demand for the extra capacity.",
    "Buyback": "Check the proposed price, size, approval stage and record date.",
    "Approval": "Check the scope of approval and whether the product can launch yet.",
    "Earnings": "Compare growth with expectations and check for one-off gains.",
    "Partnership": "Check whether the agreement is binding and includes a minimum order.",
    "Analyst view": "Check the author’s assumptions, time horizon and the risks they mention."
  };

  function showStory(parent, story) {
    let title = story.title;
    if (story.source === "NSE filing" && story.subject &&
        /disclosure under regulation 30|has informed the exchange about (bagging|buyback|capacity addition)/i.test(title)) {
      title = story.category === "New orders" ? "Order or contract reported to NSE" : story.subject + " reported to NSE";
    }
    const link = external(title, story.link);
    if (title !== story.title) link.title = story.title;
    parent.append(link, el("div", "meta", story.source + " · " + stamp(story.time)));
  }

  function showPick(pick) {
    const first = pick.stories[0];
    const row = el("article", "line");
    const stock = el("div");
    const chart = el("a", "symbol", pick.sym);
    chart.href = "/?" + new URLSearchParams({chart:pick.sym, tf:"1d"});
    chart.title = "Open daily chart for " + pick.sym;
    chart.append(el("small", null, " ↗"));
    stock.append(chart, el("div", "company", pick.name));

    const event = el("div", "event");
    event.append(el("span", "tag", first.category));
    showStory(event, first);
    const more = el("details");
    const extra = pick.stories.length - 1;
    more.append(el("summary", null, extra ? "What to check · More coverage (" + extra + ")" : "What to check"));
    more.append(el("p", "meta", checks[first.category]));
    for (const story of pick.stories.slice(1)) showStory(more, story);
    event.append(more);
    const price = el("div", "price");
    const p = pick.price;
    if (p) {
      const close = el("strong", null, "₹" + money(p.close));
      const change = el("span", "change " + (p.change > 0 ? "up" : p.change < 0 ? "down" : ""),
        (p.change > 0 ? "+" : "") + p.change.toFixed(2) + "%");
      price.append(close, change);
      if (p.turnover_cr != null) price.append(el("div", "turnover", "₹" + money(p.turnover_cr) + " cr traded"));
      price.append(el("div", p.session === run.expected_session ? "meta" : "older",
        date(p.session) + " close" + (p.session === run.expected_session ? "" : " · stale")));
    } else price.append(el("div", "meta", "Close unavailable"));
    const signals = el("div", "signals");
    const t = pick.trend;
    const sentiment = pick.sentiment;
    for (const [label, value, note] of [
      ["FinBERT sentiment", sentiment.positive.toFixed(3) + " positive",
        sentiment.neutral.toFixed(3) + " neutral · " + sentiment.negative.toFixed(3) + " negative"],
      ["20-session performance", "+" + t.excess_20.toFixed(2) + " pp vs Nifty",
        t.above_average.toFixed(2) + "% above the 20-day average"],
      ["Typical traded value", "₹" + money(t.median_cr) + " cr", "Median over 20 sessions"]
    ]) {
      const cell = el("div");
      cell.append(el("div", "meta", label), el("strong", null, value), el("div", "meta", note));
      signals.append(cell);
    }
    const timing = t.after_close ? "The last close predates the news. No price reaction has been confirmed." :
      "The session closed higher on " + t.volume_ratio.toFixed(2) + "× average volume. The day may include trading before the news.";
    const note = el("p", "timing" + (t.after_close ? " pending" : ""), timing);
    row.append(stock, event, price, signals, note);
    return row;
  }

  function renderList() {
    const archived = $("edition").selectedIndex > 0;
    const stale = snapshot.failed || Date.now() >= Date.parse(snapshot.next);
    const blocked = stale && !archived;
    const picks = blocked ? [] : run.picks;
    $("heading").textContent = archived ? "Previous shortlist" : "Shortlist";
    $("count").textContent = blocked || run.pause ? "Paused" : picks.length + " of " + run.considered + " candidates";
    $("list").replaceChildren(...picks.map(showPick));
    $("empty").hidden = picks.length > 0;
    $("headings").hidden = !picks.length;
    $("empty").textContent = blocked ? "No current scan. Waiting for fresh data." :
      run.pause || "No stocks passed every check. The shortlist is empty for this scan.";
    $("audit").hidden = blocked || run.pause || !Object.keys(run.excluded).length;
    $("summary").textContent = (run.considered - picks.length) + " excluded. Each company is counted at its first failed check.";
    $("reasons").replaceChildren(...Object.entries(run.excluded).sort((a,b) => b[1] - a[1]).map(([reason, n]) => {
      const line = el("div", "feed");
      line.append(el("span", null, reason), el("b", null, n));
      return line;
    }));
  }

  function warning(message) {
    $("warning").hidden = !message;
    $("warning").textContent = message;
  }

  function status() {
    const messages = [];
    if (snapshot.failed) messages.push("No recent items were available at " + stamp(snapshot.attempt) +
      (run ? ". Current selections are paused." : "."));
    else if (Date.now() >= Date.parse(snapshot.next)) messages.push("The next scan is overdue. Check the local schedule.");
    const coverage = snapshot.failed && !$("edition").selectedIndex ? snapshot.coverage : run.coverage;
    const problems = coverage.filter(f => !["ok","No recent items"].includes(f.status));
    if (problems.length) messages.push("Partial coverage. Check " + problems.map(f => f.source).join(", ") + ".");
    warning(messages.join(" "));
    $("next").textContent = "Scheduled daily · 8 am & 7 pm IST";
    $("feeds").replaceChildren(...coverage.map(f => {
      const line = el("div", "feed");
      const ok = f.status === "ok";
      line.append(el("span", null, f.source), el("b", ok ? null : "issue", ok ? f.count.toLocaleString("en-IN") : f.status));
      return line;
    }));
  }

  function selectRun() {
    run = snapshot.runs[$("edition").selectedIndex];
    $("loading").hidden = true;
    $("results").hidden = false;
    status();
    $("reviewed").textContent = run.reviewed.toLocaleString("en-IN") + " items screened over " + snapshot.window_hours + " hours.";
    const priceFile = run.picks.find(pick => pick.price?.link)?.price.link;
    if (priceFile) {
      const link = external("NSE daily prices (CSV)", priceFile);
      link.className = "meta";
      $("price-file").replaceChildren(link);
    } else $("price-file").replaceChildren();
    $("market").replaceChildren(...run.market.map(story => {
      const article = el("article");
      showStory(article, story);
      return article;
    }));
    if (!run.market.length) $("market").append(el("p", null, "No recent market headlines."));
    renderList();
  }

  function showSnapshot(data) {
    const previous = $("edition").selectedIndex === 1 ? run?.slot : null;
    data.runs = data.runs.filter(r => r.version === 2);
    snapshot = data;
    const f = data.forward;
    $("forward").textContent = !f ? "Forward tracking unavailable." : f.completed ?
      f.beat + " of " + f.completed + " beat Nifty. Average difference of " + f.mean_excess.toFixed(2) +
      " percentage points. " + f.pending + " pending." : "No completed observations yet. Pending picks · " + f.pending;
    if (!data.runs.length) {
      run = null;
      $("results").hidden = true;
      $("loading").hidden = false;
      $("loading").textContent = "No saved scans yet. The picker will check again at its next scheduled run.";
      $("edition").replaceChildren(new Option("No scan available"));
      $("edition").disabled = true;
      warning("No recent stories received at " + stamp(data.attempt) + ". Check the feed connection.");
      return;
    }
    $("edition").replaceChildren(...data.runs.map((r, i) => new Option((i ? "Previous" : "Latest") + " · " + stamp(r.as_of), r.slot)));
    $("edition").disabled = data.runs.length < 2;
    if (previous && data.runs.some(r => r.slot === previous)) $("edition").value = previous;
    selectRun();
  }

  async function load() {
    try {
      const response = await fetch("/news-picks.json", {cache:"no-store"});
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (data.attempt === snapshot?.attempt && run) {
        status();
        if (Date.now() >= Date.parse(snapshot.next)) renderList();
      }
      else showSnapshot(data);
    } catch {
      if (run) {
        warning("Could not check for updates. Check the last scan time.");
        if (Date.now() >= Date.parse(snapshot.next)) renderList();
      }
      else $("loading").textContent = "No news scan available. Run .venv/bin/python -m lab.news_picker in the Market Lab folder.";
    }
  }
  $("edition").onchange = selectRun;
  load();
  setInterval(() => { if (!document.hidden) load(); }, 60000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) load(); });
})();
