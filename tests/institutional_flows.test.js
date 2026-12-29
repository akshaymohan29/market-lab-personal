const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const test = require("node:test");
const {runInNewContext} = require("node:vm");

const page = readFileSync(join(__dirname, "../web/smart.html"), "utf8");
const source = page.slice(page.indexOf("const flowDate ="), page.indexOf("async function loadFlows"));
const day = "2026-12-16";
const fii = {session:day, buy:15165.96, sell:13181.55, net:1984.41, high:false, history:29};
const dii = {session:day, buy:16890.94, sell:17317.30, net:-426.36, high:false, history:29};

function fixture() {
  const nodes = new Map();
  function get(id) {
    if (!nodes.has(id)) nodes.set(id, {
      dataset:{}, firstElementChild:{style:{}}, lastElementChild:{},
      querySelector: selector => get(id + selector)
    });
    return nodes.get(id);
  }
  const render = runInNewContext(source + "\nrenderFlows", {$: get});
  return {get, show: (FII, DII, extra = {}) => render({rows:{FII, DII}, configured:true, expected:day, ...extra})};
}

test("cash figures keep two decimals, signed crore labels and proportional net bars", () => {
  const {get, show} = fixture();
  show(fii, dii);
  assert.equal(get("flow-fii.flow-value").textContent, "+₹1,984.41 cr");
  assert.equal(get("flow-dii.flow-value").textContent, "−₹426.36 cr");
  assert.equal(get("flow-dii.flow-gross").lastElementChild.textContent, "Sell ₹17,317.30 cr");
  assert.equal(get("flow-fii").dataset.direction, "buy");
  assert.equal(get("flow-dii").dataset.direction, "sell");
  assert.equal(get("flow-fii.flow-scale").firstElementChild.style.width, "50%");
  const width = parseFloat(get("flow-dii.flow-scale").firstElementChild.style.width);
  assert.ok(Math.abs(width - 50 * 426.36 / 1984.41) < 1e-8);
});

test("a high sale, a flat net and a missing report remain distinct across refreshes", () => {
  const {get, show} = fixture();
  show({...fii, session:"2026-12-15"}, {...dii, high:true});
  assert.equal(get("flow-dii.flow-high").hidden, false);
  assert.equal(get("flow-fii.flow-date").dateTime, "2026-12-15");
  assert.equal(get("flow-fii.flow-scale").hidden, true);
  show({...fii, sell:fii.buy, net:0}, null, {failed:["DII"], error:"DII refresh failed."});
  assert.equal(get("flow-fii.flow-side").textContent, "Flat");
  assert.equal(get("flow-fii.flow-value").textContent, "₹0.00 cr");
  assert.equal(get("flow-dii.flow-value").textContent, "—");
  assert.equal(get("flow-dii.flow-side").textContent, "Refresh failed");
  assert.equal(get("flow-dii.flow-high").hidden, true);
  assert.equal(get("flow-status").textContent, "DII refresh failed.");
  show(fii, null);
  assert.equal(get("flow-dii.flow-side").textContent, "Report pending");
});

test("the public cash report shows its source and its own refresh errors without a token", () => {
  const {get, show} = fixture();
  show(fii, dii, {configured:false, source:"public"});
  assert.equal(get("flow-status").textContent, "Upstox · Public cash report");
  show(fii, dii, {configured:false, source:"public", error:"Public report unavailable."});
  assert.equal(get("flow-status").textContent, "Public report unavailable.");
});
