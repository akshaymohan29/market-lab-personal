const test = require("node:test");
const assert = require("node:assert/strict");
const alerts = require("../web/radar-alerts.js");

const day = "2026-12-11";
const ctx = {expected_daily: day, watched: ["TCS"]};
const stock = {sym:"TCS", strategy:"VCP tightening break", exit:"rr3_40", as_of:day,
  trades:8, wins:2, win:25, avgR:0.3};
const ready = {...stock, state:"FORMING", trigger:100};
const signal = {...stock, status:"SIGNAL", signal_date:day};
const stop = {...stock, status:"CLOSED", reason:"stop", exit_date:day, t_out:1760000000};
const scan = (time, data = {}) => ({session:day, time, forming:[], open:[], signals:[], recent:[], ...data});
const advance = (prev, live, prefs = {}, context = ctx) =>
  alerts.advance(prev, live, context, {...alerts.defaults, ...prefs}, ["ABC"]);
const empty = advance(null, scan(1)).next;

test("identical symbols in both paper accounts have independent alerts", () => {
  const book = {as_of:day, pending:[{sym:"TCS", budget:70000}], held:{}, exits:[]};
  const compound = {book:{...book, mode:"compound", pending:[{sym:"TCS", budget:210000}]}};
  const live = time => scan(time,{opportunities:{book,compound}});
  const first = advance(empty,live(2));
  assert.equal(first.changes.length,2);
  assert.match(first.changes[1].strategy,/reinvestment/);
  assert.match(first.changes[1].detail,/210000/);
  assert.equal(new Set(first.next.active).size,2);
  assert.equal(advance(first.next,live(3)).changes.length,0);
});

test("paper queue, entry and exit alerts respect scope and deduplicate", () => {
  const item = {sym:"TCS",budget:50000};
  const book = {as_of:day,pending:[item],held:{},exits:[]};
  const live = time => scan(time,{opportunities:{book}});
  const first = advance(empty,live(2));
  assert.equal(first.changes[0].flags[0].label,"Paper queued");
  assert.equal(advance(first.next,live(3)).changes.length,0);
  assert.equal(advance(empty,live(2),{scope:"stars"}).changes.length,0);
  book.pending = [];
  book.held.TCS = {...item,opened:day,entry:2500,qty:19};
  assert.equal(advance(empty,live(2)).changes[0].flags[0].label,"Paper entry");
  book.held = {};
  book.exits = [{...item,closed:day,reason:"stop",pnl:-1000}];
  assert.equal(advance(empty,live(2)).changes[0].flags[0].type,"risk");
});

test("win rate threshold is strict, separate from sample size and average net R", () => {
  assert.deepEqual(alerts.warnings(stock), []);
  assert.deepEqual(alerts.warnings({...stock, trades:4, wins:1}).map(f => f.label), ["Limited history"]);
  assert.deepEqual(alerts.warnings({...stock, trades:0, wins:0, avgR:null}).map(f => f.label), ["No history"]);
  assert.deepEqual(alerts.warnings({...stock, trades:5, wins:1, avgR:-0.2}).map(f => f.type), ["history", "risk"]);
  assert.equal(alerts.score({...stock, wins:0, win:0}), "0/8 won (0%) · +0.3R avg");
});

test("Radar reports the market-wide dip goal separately from any profit", () => {
  const dip = {...stock, goal_pct:10, wins:1, win:12.5};
  assert.equal(alerts.score(dip), "1/8 earned ≥10% net (12.5%) · +0.3R avg");
  assert.equal(alerts.warnings(dip)[0].label, "Goal hit rate below 25%");
});

test("first scan is quiet, identical scans, reloading and sorting do not repeat alerts", () => {
  const live = scan(2, {forming:[ready]});
  assert.equal(advance(null, live).changes.length, 0);
  const {next, changes} = advance(empty, live);
  assert.equal(changes.length, 1);
  assert.equal(next.history[0].unread, true);
  assert.equal(advance(next, live), null);
  const again = advance(JSON.parse(JSON.stringify(next)), scan(3, {forming:[{...ready, trigger:102}]}));
  assert.equal(again.changes.length, 0);
  assert.equal(again.next.history.length, 1);
  const missing = advance(next, scan(4)).next;
  assert.equal(advance(missing, scan(5, {forming:[ready]})).changes.length, 0);
});

test("new setup, newly weak history and confirmed signal are distinct changes", () => {
  const first = advance(empty, scan(2, {forming:[ready]}));
  const second = advance(first.next, scan(3, {forming:[{...ready, wins:1, avgR:-0.2}]}));
  assert.equal(second.changes.length, 1);
  assert.equal(second.changes[0].flags.length, 3);
  const third = advance(second.next, scan(4, {signals:[{...signal, wins:1, avgR:-0.2}]}));
  assert.equal(third.changes[0].flags[0].type, "signal");
  assert.equal(third.next.history.length, 3);
});

test("the next session only repeats a continuous condition if it clears and returns", () => {
  const active = advance(empty, scan(2, {forming:[ready]})).next;
  const monday = "2026-12-14";
  const live = scan(3, {session:monday, forming:[{...ready, as_of:monday}]});
  assert.equal(advance(active, live, {}, {expected_daily:monday}).changes.length, 0);
  const cleared = advance(active, scan(3)).next;
  assert.equal(advance(cleared, {...live, time:4}, {}, {expected_daily:monday}).changes.length, 1);
});

test("only current-session stops or gap stops qualify and stale scans cannot clear state", () => {
  const recent = [stop, {...stop, sym:"GAP", reason:"gap_stop"}, {...stop, sym:"OLD", exit_date:"2026-12-10"},
    {...stop, sym:"TARGET", reason:"target"}, {...stop, sym:"TIME", reason:"time"}];
  const live = scan(2, {recent, open:[{...stock, status:"OPEN", avgR:-1, as_of:"2026-12-10"}]});
  assert.deepEqual(advance(empty, live).changes.map(row => row.sym), ["TCS","GAP"]);
  assert.equal(advance(empty, live, {risk:false}).changes.length, 0);
  assert.equal(advance(empty, live, {}, {expected_daily:"2026-12-14"}), null);
});

test("watch scopes, switches and strategy-specific alerts are independent", () => {
  const live = scan(2, {signals:[signal, {...signal, strategy:"Bull flag"}, {...signal, sym:"ABC"}]});
  assert.equal(advance(empty, live, {scope:"watched"}).changes.length, 2);
  assert.deepEqual(advance(empty, live, {scope:"stars"}).changes.map(r => r.sym), ["ABC"]);
  const muted = advance(empty, live, {signal:false});
  assert.equal(muted.changes.length, 0);
  assert.equal(advance(muted.next, {...live, time:3}).changes.length, 0);
  const riskOnly = scan(4, {forming:[{...ready, avgR:-0.122, wins:0}]});
  assert.deepEqual(advance(empty, riskOnly, {setup:false, history:false}).changes[0].flags.map(f => f.type), ["risk"]);
});
