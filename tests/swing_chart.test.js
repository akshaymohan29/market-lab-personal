const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const test = require("node:test");
const {runInNewContext} = require("node:vm");

const source = readFileSync(join(__dirname, "../web/swing-chart.js"), "utf8");
const {createSwingChartStudy, swingSession, visibleTradeSpan, visibleSwingSetup} = runInNewContext(
  source + "\n({createSwingChartStudy, swingSession, visibleTradeSpan, visibleSwingSetup})",
  {document: {createElement: () => ({style: {}})}}
);
const midnight = Date.parse("2026-12-16T00:00:00+05:30") / 1000;
const morning = midnight + 9 * 3600 + 15 * 60;
const sessions = new Map([[swingSession(midnight), midnight]]);

test("switching strategy clears previous lines and aligns each study to the displayed IST candle", () => {
  const plotted = [], labels = [];
  const legend = {
    replaceChildren() { labels.length = 0; },
    append(label) { labels.push(label.textContent); },
    get childElementCount() { return labels.length; }
  };
  const chart = {addLineSeries() {
    const index = plotted.push([]) - 1;
    return {setData(rows) { plotted[index] = Array.from(rows, r => [r.time, r.value]); }};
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
