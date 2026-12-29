const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const script = readFileSync(join(__dirname, "../web/stock-bookmarks.js"), "utf8");
const tick = () => new Promise(resolve => setImmediate(resolve));

function openPage(storage, fetch) {
  const window = new EventTarget();
  const localStorage = {
    get length() { return storage.size; },
    key: index => [...storage.keys()][index],
    getItem: key => storage.get(key) ?? null,
    setItem: (key, value) => storage.set(key, value),
    removeItem: key => storage.delete(key),
  };
  vm.runInNewContext(script, {window, localStorage, fetch, Event, AbortSignal, navigator: {}});
  return window.stockBookmarks;
}

function star(bookmarks, symbol) {
  const button = {setAttribute() {}};
  bookmarks.bindStar(button, symbol);
  return button.onclick();
}

test("a star clicked before the first read survives closing and reopening", async () => {
  const storage = new Map();
  const firstPage = openPage(storage, (_url, options) => {
    assert.equal(options.method, undefined);
    return new Promise(() => {});
  });
  star(firstPage, "RELIANCE");
  await tick();

  const calls = [];
  const fetch = async (_url, options) => {
    if (options.method === "POST") calls.push(JSON.parse(options.body));
    return Response.json({symbols: ["RELIANCE"]});
  };
  const reopened = openPage(storage, fetch);
  await tick();
  assert.deepEqual(calls, [{action: "set", symbol: "RELIANCE", starred: true}]);
  assert.deepEqual(Array.from(reopened.list()), ["RELIANCE"]);

  openPage(storage, fetch);
  await tick();
  assert.equal(calls.length, 1);
});

test("a failed removal is retried on reopen and keeps other bookmarks", async () => {
  const storage = new Map();
  const firstPage = openPage(storage, async (_url, options) => {
    if (options.method === "POST") return new Response(null, {status: 503});
    return Response.json({symbols: ["M&M", "TCS"]});
  });
  await tick();
  await star(firstPage, "M&M");
  assert.deepEqual(Array.from(firstPage.list()), ["M&M", "TCS"]);

  const calls = [];
  const reopened = openPage(storage, async (_url, options) => {
    if (options.method === "POST") calls.push(JSON.parse(options.body));
    return Response.json({symbols: ["TCS"]});
  });
  await tick();
  assert.deepEqual(calls, [{action: "set", symbol: "M&M", starred: false}]);
  assert.deepEqual(Array.from(reopened.list()), ["TCS"]);
});
