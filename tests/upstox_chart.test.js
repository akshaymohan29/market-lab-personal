const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const test = require("node:test");
const {runInNewContext} = require("node:vm");

const source = readFileSync(join(__dirname, "../web/upstox-live.js"), "utf8");
const flush = () => new Promise(resolve => setImmediate(resolve));
const element = () => ({dataset: {}, classList: {toggle() {}}, setAttribute() {}, append() {}});

async function chartFixture() {
  const base = {configured: true, settings: {enabled: true, pinned: []}, state: "streaming", selected: ["TCS"], quotes: {}};
  const leases = [], candles = [];
  let latest, tick, fits = 0;
  const response = json => ({ok: true, json: async () => json});
  const context = {
    AbortSignal, URLSearchParams,
    crypto: {randomUUID: () => "00000000-0000-4000-8000-000000000000"},
    document: {createElement: element, getElementById: () => null, addEventListener() {}},
    addEventListener() {}, requestAnimationFrame() {}, cancelAnimationFrame() {},
    setInterval(callback, ms) { if (ms === 2000) tick = callback; },
    fetch(url, options) {
      if (url.endsWith("/lease")) {
        const {sym} = JSON.parse(options.body);
        return new Promise(resolve => leases.push({sym, resolve: () => resolve(response({ok: true}))}));
      }
      return Promise.resolve(response(url.includes("?sym=") ? {...base, ...latest} : base));
    },
    LightweightCharts: {createChart: () => ({
      addCandlestickSeries: () => ({setData: rows => candles.push(Array.from(rows, row => row.time)), setMarkers() {}}),
      addLineSeries: () => ({setData() {}}), timeScale: () => ({fitContent() { fits++; }})
    })}
  };
  const button = element(), panel = element();
  const library = runInNewContext(source + "\nUpstoxLive", context);
  library.chart({button, panel, indicators: element(), pin: element(), note: element(), meter: element(),
    history: element(), oldPrice: element(), layers: {}, symbol: () => "TCS", visible: () => true, isIndex: () => false});
  await flush();
  return {button, panel, leases, candles, poll: () => tick(), fits: () => fits,
    supply(data) { latest = data; }};
}

test("a quick close and reopen releases the old lease before acquiring the new one", async () => {
  const live = await chartFixture();
  live.button.onclick();
  await flush();
  live.button.onclick();
  live.button.onclick();
  await flush();
  assert.deepEqual(live.leases.map(row => row.sym), ["TCS"]);
  live.leases[0].resolve();
  await flush();
  assert.deepEqual(live.leases.map(row => row.sym), ["TCS", null]);
  live.leases[1].resolve();
  await flush();
  assert.deepEqual(live.leases.map(row => row.sym), ["TCS", null, "TCS"]);
  live.leases[2].resolve();
  await flush();
  assert.equal(live.panel.hidden, false);
});

test("the live chart refits after the feed rolls into another session", async () => {
  const live = await chartFixture();
  const first = 1797392700;
  live.supply({version: 1, candles: [{time: first}]});
  live.button.onclick();
  await flush();
  live.leases[0].resolve();
  await flush();
  assert.equal(live.fits(), 1);
  live.supply({version: 2, candles: [{time: first}, {time: first + 60}]});
  await live.poll();
  assert.equal(live.fits(), 1);
  live.supply({version: 3, candles: [{time: first + 86400}]});
  await live.poll();
  assert.equal(live.fits(), 2);
  assert.deepEqual(live.candles.at(-1), [first + 86400]);
});

test("earlier candles arriving after the first live tick become visible once", async () => {
  const live = await chartFixture();
  const first = 1797392700;
  live.supply({version: 1, candles: [{time: first + 120}]});
  live.button.onclick();
  await flush();
  live.leases[0].resolve();
  await flush();
  assert.equal(live.fits(), 1);
  live.supply({version: 2, candles: [0, 60, 120].map(delta => ({time: first + delta}))});
  await live.poll();
  assert.equal(live.fits(), 2);
  live.supply({version: 3, candles: [0, 60, 120, 180].map(delta => ({time: first + delta}))});
  await live.poll();
  assert.equal(live.fits(), 2);
});
