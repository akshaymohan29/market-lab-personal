const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const test = require("node:test");
const {runInNewContext} = require("node:vm");

const source = ["strategy-picker.js", "swing-chart.js"]
  .map(file => readFileSync(join(__dirname, "../web", file), "utf8")).join("\n");
const {createSwingChartStudy, swingSession, swingTradePricePath, visibleTradeSpan, visibleSwingSetup} = runInNewContext(
  source + "\n({createSwingChartStudy, swingSession, swingTradePricePath, visibleTradeSpan, visibleSwingSetup})",
  {document: {createElement: () => ({style: {}})}}
);
const midnight = Date.parse("2026-12-16T00:00:00+05:30") / 1000;
const morning = midnight + 9 * 3600 + 15 * 60;
const sessions = new Map([[swingSession(midnight), midnight]]);

test("pending signal details show estimates without inventing an entry or a return", () => {
  const {renderOpenSwingTrade} = runInNewContext(source + "\n({renderOpenSwingTrade})");
  const signal = {status:"SIGNAL", side:1, signal_date:"2026-12-30", t_in:morning,
    p_in:383.8, stop:364.76, target:440.92, mkt_up:true, rs63:12.5};
  const result = {sym:"NYKAA", strat:"Example strategy", exit:"rr3_40", exit_name:"3R or 40 days", as_of:"2026-12-30", state:{state:"SIGNAL"}};
  const html = renderOpenSwingTrade(result, signal);
  for (const text of ["Signal pending", "Entry pending", "Return pending", "30 Dec 2026", "Next trading session open", "₹383.80", "₹364.76", "₹440.92", "₹19.04", "3.00 : 1", "3R or 40 days", "+12.5 pp", "vs estimate"])
    assert.ok(html.includes(text),text);
  assert.doesNotMatch(html, /Open · Simulated|Entry at open|Open return after costs|Net return after costs|Sessions held|Price by session|data-return=/);
});

test("historical signals and delayed replay remain unconfirmed and optional levels stay optional", () => {
  const {renderOpenSwingTrade} = runInNewContext(source + "\n({renderOpenSwingTrade})");
  const signal = {status:"SIGNAL", side:1, signal_date:"2026-12-30", p_in:100, stop:95, target:null};
  const result = {strat:"Bull flag", exit:"trail3", exit_name:"3-ATR trailing stop", as_of:"2026-12-30"};
  const stale = renderOpenSwingTrade({...result,history_stale:true}, signal);
  assert.match(stale,/Historical signal/);
  assert.match(stale,/Awaiting updated daily data/);
  assert.match(stale,/No fixed target/);
  assert.doesNotMatch(stale,/NaN|undefined|Invalid Date|Latest close|Sessions until time exit/);
  const delayed = renderOpenSwingTrade({...result,state:{entry_session_started:true}},signal);
  assert.match(delayed,/Awaiting daily replay/);
  assert.match(delayed,/Entry pending/);
  const unsafe = renderOpenSwingTrade({...result,exit_name:'<img src=x onerror=alert(1)>'},signal);
  assert.doesNotMatch(unsafe,/<img/);
  assert.match(unsafe,/&lt;img/);
});

test("returning to a strategy preserves its selected version ahead of the ranked exit", () => {
  const {createStrategyExitMemory, BREADTH_STRATEGY} = runInNewContext(source + "\n({createStrategyExitMemory, BREADTH_STRATEGY})");
  const memory = createStrategyExitMemory();
  const defaults = {[BREADTH_STRATEGY]:"breadth_run30"};
  memory.remember(BREADTH_STRATEGY, "breadth_growth30");
  const bull = memory.choose("Bull flag", {ranked:"rr3_40", defaults});
  assert.equal(bull, "rr3_40");
  memory.remember("Bull flag", bull);
  assert.equal(memory.choose(BREADTH_STRATEGY, {ranked:"breadth_run30", defaults}), "breadth_growth30");
  assert.equal(memory.choose("Bull flag", {defaults}), "rr3_40");
  // An intentional version change takes precedence and becomes the next remembered selection.
  const earlier = memory.choose(BREADTH_STRATEGY, {explicit:"breadth_run30", defaults});
  memory.remember(BREADTH_STRATEGY, earlier);
  assert.equal(memory.choose(BREADTH_STRATEGY, {ranked:"breadth_growth30", defaults}), "breadth_run30");
  // A later radar link explicitly selects the experiment again.
  assert.equal(memory.choose(BREADTH_STRATEGY, {explicit:"breadth_growth30", defaults}), "breadth_growth30");
});

test("saved simulations and ordinary default exits stay independent across switches", () => {
  const {createStrategyExitMemory, BREADTH_STRATEGY, BREADTH_SAVED} = runInNewContext(
    source + "\n({createStrategyExitMemory, BREADTH_STRATEGY, BREADTH_SAVED})");
  const memory = createStrategyExitMemory();
  const defaults = {[BREADTH_STRATEGY]:"breadth_run30"};
  memory.remember(BREADTH_STRATEGY, "");
  assert.equal(memory.choose(BREADTH_STRATEGY, {defaults}), "breadth_run30");
  memory.remember(BREADTH_STRATEGY, BREADTH_SAVED);
  assert.equal(memory.choose("Pullback to 20 EMA", {defaults}), "");
  memory.remember("Pullback to 20 EMA", "");
  assert.equal(memory.choose(BREADTH_STRATEGY, {ranked:"breadth_run30", defaults}), BREADTH_SAVED);
  assert.equal(memory.choose("Pullback to 20 EMA", {ranked:"rr3_40", defaults}), "");
  assert.equal(memory.choose("Bull flag", {explicit:"", ranked:"rr3_40", defaults}), "");
});

test("custom versions have distinct labels in both exit lists and trade details", () => {
  const {swingExitChoices, swingExitLabel, BREADTH_STRATEGY} = runInNewContext(
    source + "\n({swingExitChoices, swingExitLabel, BREADTH_STRATEGY})");
  const exits = {rr3_40:"3R", breadth_run30:"+10.5%", breadth_growth30:"+20.5%"};
  const labels = new Map(swingExitChoices(exits, BREADTH_STRATEGY));
  assert.match(labels.get("breadth_growth30"), /Experimental revision.*20\.5%/);
  assert.match(labels.get("breadth_run30"), /Earlier version.*10\.5%/);
  assert.equal(swingExitLabel("rr3_40", "3R"), "3R");
});

test("every Swing Lab link selects the allocated trade by stock and entry date with its own costs", () => {
  const {savedSwingChart, savedSwingSummary, renderOpenSwingTrade} = runInNewContext(
    source + "\n({savedSwingChart, savedSwingSummary, renderOpenSwingTrade})"
  );
  const report = JSON.parse(readFileSync(join(__dirname, "../web/swing-recent.json"), "utf8"));
  const fills = report.rows.find(r => r.rule === report.name).simulations;
  const date = time => new Date(swingSession(time) * 86400000).toISOString().slice(0, 10);
  for (const row of fills) {
    const chart = savedSwingChart(report, row.symbol, row.bought);
    const t = chart.selected;
    assert.equal(chart.exit, report.exit);
    assert.equal(chart.summary.n, fills.filter(x => x.symbol === row.symbol).length);
    assert.ok(chart.trades.includes(t));
    assert.deepEqual([date(t.t_in), date(t.t_out), t.days, t.signal_date], [row.bought, row.sold, row.sessions, row.signal]);
    assert.deepEqual([t.p_in, t.stop, t.target, t.p_out], [row.entry, row.stop, row.target, row.exit]);
    assert.deepEqual([t.quantity, t.debit, t.pnl, t.goal_met], [row.quantity, row.debit, row.pnl, row.goal_met]);
    assert.equal(t.pct.toFixed(2), (row.pnl / row.debit * 100).toFixed(2));
  }
  const craftsman = savedSwingChart(report, "CRAFTSMAN", "2026-01-12");
  const t = craftsman.selected;
  assert.deepEqual([t.p_in, t.p_out, t.days, t.quantity, t.pct, t.pnl], [7589, 7876.5, 30, 19, 3.44, 4979.05]);
  for (const html of [savedSwingSummary(t), renderOpenSwingTrade(craftsman, t)]) {
    assert.match(html, /Below goal/);
    assert.match(html, /3\.44%/);
    assert.match(html, /4,979\.05/);
    assert.doesNotMatch(html, /7,854\.73|3\.16%/);
  }
  // The old 1 ATR replay allowed another entry while this position was still held.
  assert.throws(() => savedSwingChart(report, "CRAFTSMAN", "2026-01-21"), /missing/);
  assert.throws(() => savedSwingChart({...report, exit:"breadth_atr"}, "CRAFTSMAN"), /unavailable/);
  assert.equal(savedSwingChart(report, "NO_FILLS").trades.length, 0);
});

test("dip chart distinguishes price gains, net hits and a server running the old exit", () => {
  const {breadthScore, tradeGoalLabel, swingExitChoices, BREADTH_STRATEGY} = runInNewContext(
    source + "\n({breadthScore, tradeGoalLabel, swingExitChoices, BREADTH_STRATEGY})"
  );
  const exits = {rr3_40:"3R", breadth_run30:"30 sessions", breadth_price30:"10%", breadth_atr:"Original"};
  assert.equal(swingExitChoices(exits, BREADTH_STRATEGY).length, 4);
  assert.equal(swingExitChoices(exits, "Bull flag").length, 1);
  assert.match(breadthScore({win:80}), /Restart Market Lab/);
  const html = breadthScore({goal_pct:10, goal_sessions:30, n:5, wins:0, win:0, profitable:2, price_runs:1, avg_net:-2.2});
  for (const text of ["≥10% net / trade", "within 30 sessions", "0/5", "1/5", "Other gains 2", "-2.2%"]) assert.ok(html.includes(text));
  assert.match(tradeGoalLabel({goal_met:false, pct:1}), /Below goal/);
  assert.match(tradeGoalLabel({goal_met:false, pct:12, days:31}), /Beyond 30 sessions/);
  assert.match(tradeGoalLabel({goal_met:true}), /Goal met/);
  assert.equal(tradeGoalLabel({status:"OPEN"}), "");
});

test("the revised experiment opens its allocated trade with a 20.5% target and the same net profit", () => {
  const {savedSwingChart} = runInNewContext(source + "\n({savedSwingChart})");
  const report = JSON.parse(readFileSync(join(__dirname, "../web/swing-growth.json"), "utf8"));
  for (const t of report.rows[0].simulations) {
    const chart = savedSwingChart(report, t.symbol, t.bought);
    assert.equal(chart.exit, "breadth_growth30");
    assert.match(chart.exit_name, /Experimental/);
    const selected = chart.selected;
    assert.equal(selected.pct.toFixed(2), t.net_pct.toFixed(2));
    assert.equal(selected.goal_met, t.goal_met);
    assert.equal(selected.pnl, t.pnl);
    assert.equal(selected.target, t.target);
    assert.equal(selected.days, t.sessions);
    assert.equal(selected.quantity, t.quantity);
  }
});

test("legacy daily charts use the trade window and end at the simulated fill", () => {
  const next = morning + 86400;
  const result = {sym: "TEST"};
  const trade = {t_in: morning, t_out: next, p_out: 120, days: 2};
  const candles = [-1, 0, 1, 2].map((offset, index) => ({
    time: midnight + offset * 86400, close: 100 + index, volume: 700
  }));
  const chart = {sym: "TEST", tf: "1d", candles};
  const path = swingTradePricePath(result, trade, chart);
  assert.deepEqual(Array.from(path, row => Array.from(row)), [["2026-12-16", 101], ["2026-12-17", 120]]);
  assert.equal(swingTradePricePath(result, trade, {...chart, candles: candles.slice(2)}).length, 0);
  assert.equal(swingTradePricePath(result, trade, {...chart, tf: "5m"}).length, 0);
  assert.equal(swingTradePricePath(result, trade, {...chart, sym: "OTHER"}).length, 0);
  assert.equal(swingTradePricePath(result, {...trade, price_path: path}), path);
});

test("switching strategy clears previous lines and aligns each study to the displayed IST candle", () => {
  const plotted = [], labels = [], colors = [];
  const legend = {
    replaceChildren() { labels.length = 0; },
    append(label) { labels.push(label.textContent); },
    get childElementCount() { return labels.length; }
  };
  const chart = {addLineSeries(options) {
    const index = plotted.push([]) - 1;
    colors[index] = options.color;
    return {
      setData(rows) { plotted[index] = Array.from(rows, r => [r.time, r.value]); },
      applyOptions({color}) { colors[index] = color; }
    };
  }};
  const study = createSwingChartStudy(legend, () => chart);
  const line = (label, value) => ({label, points: [[morning - 86400, 90], [morning, value]]});
  const first = {indicators: {series: [line("20 EMA", 100), line("50 SMA", 102)], readings: []}};
  const next = {indicators: {series: [line("200 SMA", 97)], readings: [{label:"RSI(2)", value:8, unit:""}]}};
  study.show(first, sessions);
  assert.deepEqual(plotted, [[[midnight, 100]], [[midnight, 102]]]);
  study.show(next, sessions);
  assert.deepEqual(plotted, [[[midnight, 97]], []]);
  assert.deepEqual(labels, ["200 SMA ₹97", "RSI(2) 8"]);
  study.show({...next, strat:"Market-wide dip in an uptrend"}, sessions);
  assert.equal(colors[0], "#a21caf");
  study.show(next, sessions);
  assert.equal(colors[0], "#7c3aed");
  study.show(next, null);
  assert.deepEqual(plotted, [[], []]);
  assert.match(labels[0], /daily chart/);
  study.show(null, sessions);
  assert.ok(legend.hidden);
  assert.deepEqual(labels, []);
});

test("future and expired trade labels stay outside the visible chart", () => {
  const scale = {timeToCoordinate: time => time};
  const span = (status, t_in, t_out) => visibleTradeSpan({status, t_in, t_out}, scale, 400, time => time);
  assert.equal(span("OPEN", 460), null);
  assert.equal(span("SIGNAL", 460), null);
  assert.equal(span("SIGNAL", -1), null);
  assert.equal(span("CLOSED", -10, -5), null);
  assert.equal(span("CLOSED", 401, 450), null);
  assert.equal(span("CLOSED", -10, 30).end, 30);
  assert.equal(span("OPEN", -5).end, 398);
  assert.equal(span("SIGNAL", 395).start, 330);
});

test("forming levels require the actual setup session in view", () => {
  const result = {as_of: "2026-12-16", state: {state: "FORMING"}};
  const scale = {width: () => 400, timeToCoordinate: time => time === midnight ? 380 : null};
  assert.equal(visibleSwingSetup(result, scale, sessions), true);
  assert.equal(visibleSwingSetup(result, scale, new Map()), false);
  assert.equal(visibleSwingSetup(result, {...scale, width: () => 350}, sessions), false);
});
