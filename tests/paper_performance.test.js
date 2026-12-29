const test = require("node:test");
const assert = require("node:assert/strict");
const performanceFor = require("../web/paper-performance.js");

test("the open gain uses unrounded closes, costs once and no pending orders", () => {
  const book = {
    held: {
      A: {qty: 1000, entry: 100, mark: 102.000007, debit: 100200},
      B: {qty: 100, entry: 50, mark: 55, debit: 5050}
    },
    pending: [{sym:"C", budget:10000}], exits: [], realized: 0, withdrawn: 0,
    equity: 302250.01,
    daily: {"2026-05-07":302250.01, "2026-05-05":300000, "2026-05-06":299800}
  };
  const out = performanceFor(book, 300000);
  assert.ok(out.reconciled);
  assert.equal(out.gross, 250001);
  assert.equal(out.cost, 25000);
  assert.equal(out.unrealised, 225001);
  assert.equal(out.net, 225001);
  assert.equal(out.realised, 0);
  assert.deepEqual(out.open.map(t => t.net), [180001, 45000]);
  assert.equal(out.open[0].share.toFixed(1), "80.0");
  assert.deepEqual(out.daily.map(d => d.change), [245001, -20000, null]);
  assert.deepEqual(out.daily.map(d => d.changePct), [245001 * 100 / 29980000, -20000 * 100 / 30000000, null]);
  assert.deepEqual(out.daily.map(d => d.net), [225001, -20000, 0]);
});

test("use the simulated fill for a closed trade, even if the session closed higher", () => {
  const book = {
    held: {B:{qty:10, entry:100, mark:95, debit:1050}},
    exits: [{sym:"A", qty:10, entry:100, debit:1050, mark:150, exit:125, closed:"2026-01-30", pnl:200}],
    realized: 200, equity: 99900, withdrawn: 200,
    daily: {"2026-01-30":100100, "2026-02-02":100100}
  };
  const out = performanceFor(book, 100000);
  assert.ok(out.reconciled);
  assert.equal(out.closed[0].gross, 25000);
  assert.equal(out.realised, 20000);
  assert.equal(out.unrealised, -10000);
  assert.equal(out.net, 10000);
  assert.equal(out.open[0].share, undefined);
  assert.equal(out.daily[0].change, 0);
  assert.equal(out.daily[0].changePct, 0);
  assert.equal(out.daily[0].net, out.net);
  assert.equal(performanceFor({...book, equity:99901}, 100000).reconciled, false);
});

test("a missing close prevents both adjacent daily changes, without inventing a loss", () => {
  const book = {held:{}, exits:[], realized:0, withdrawn:0, equity:100000};
  assert.deepEqual(performanceFor(book,100000).daily, []);
  book.daily = {"2026-01-01":100000, "2026-01-02":null, "2026-01-05":100000};
  const out = performanceFor(book,100000);
  assert.deepEqual(out.daily.map(d => d.change), [null, null, null]);
  assert.deepEqual(out.daily.map(d => d.changePct), [null, null, null]);
  assert.equal(out.daily[1].net, null);
});

test("daily percentage uses the previous session across a holiday and handles a zero balance", () => {
  const book = {held:{}, exits:[], realized:0, withdrawn:0, equity:100000,
    daily: {"2026-12-24":307446.57, "2026-12-28":310550.57, "2026-12-29":0, "2026-12-30":100000}};
  const [recovery, loss, gain, first] = performanceFor(book, 300000).daily;
  assert.equal(gain.change, 310400);
  assert.equal(gain.changePct.toFixed(2), "1.01");
  assert.equal(loss.changePct, -100);
  assert.equal(recovery.changePct, null);
  assert.equal(first.changePct, null);
});
