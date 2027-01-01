const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const test = require("node:test");
const {runInNewContext} = require("node:vm");
const source = readFileSync(join(__dirname, "../web/price-extremes.js"), "utf8");
const record = {sym:"PARAS", status:"ready", scope:"all_time",
  high:{price:1662, date:"2026-12-22"}, low:{price:222.78, date:"2023-03-28"},
  listing_price:{price:469, date:"2021-10-01"},
  coverage:{start:"2021-10-01", end:"2026-12-29", listing:"2021-10-01"}};
function ui(fetch = () => {}) {
  const window = {};
  runInNewContext(source, {window, fetch, AbortSignal});
  return window.PriceExtremes;
}

test("both tiles show adjusted prices, record dates and completed coverage", () => {
  const html = ui().render(record);
  for (const text of ["All-time high", "₹1,662.00", "22 Dec 2026", "All-time low", "₹222.78", "28 Mar 2023", "29 Dec 2026", "High/low split/bonus adjusted", "From listing", "NSE listing date<b>1 Oct 2021", "Listing price<b>₹469.00", "First-day NSE open · original"])
    assert.ok(html.includes(text), text);
  assert.equal((html.match(/Last reached/g) || []).length, 2);
});

test("partial history, loading and unavailable values remain explicit", () => {
  const helper = ui();
  const partial = helper.render({...record, scope:"recorded"});
  assert.match(partial, /Recorded high/);
  assert.match(partial, /Recorded low/);
  assert.match(partial, /Full listing history unavailable/);
  assert.doesNotMatch(partial, /All-time/);
  assert.match(helper.render(), /Loading history/);
  assert.match(helper.render({status:"unavailable"}), /History unavailable/);
  assert.doesNotMatch(helper.render({status:"unavailable"}), /₹0/);
  // The first cached daily session is not a substitute for the exchange listing date.
  const olderListing = helper.render({...record, scope:"recorded",
    coverage:{start:"2010-01-01", end:"2026-12-29", listing:"1995-04-03"}});
  assert.match(olderListing, /NSE listing date<b>3 Apr 1995/);
  assert.match(helper.render({...record, coverage:{start:"2010-01-01"}}), /NSE listing date<b>Date unavailable/);
  assert.doesNotMatch(olderListing, /469\.00/);
  assert.match(helper.render({...record, listing_price:null}), /Listing-day price unavailable/);
  assert.doesNotMatch(helper.render({...record, listing_price:{price:NaN, date:"2021-10-01"}}), /NaN|469\.00/);
});

test("provider text cannot inject markup and invalid dates are handled", () => {
  const html = ui().render({...record, adjustment:'<img src=x onerror=alert(1)>',
    high:{price:120, date:'<script>alert(1)</script>'}, low:{price:80, date:"2026-02-30"}});
  assert.doesNotMatch(html, /<img|<script|onerror|Invalid Date/);
  assert.match(html, /Date unavailable/);
});

test("old running servers use the saved snapshot for the same stock only", async () => {
  const urls = [];
  const helper = ui(async url => {
    urls.push(url);
    return url.startsWith("/api/") ? {ok:false} : {ok:true, json:async () => record};
  });
  assert.equal((await helper.load("PARAS")).low.price, 222.78);
  assert.deepEqual(urls, ["/api/research/extremes?sym=PARAS", "/price-extremes/PARAS.json"]);
  assert.equal((await helper.load("TCS")).status, "unavailable");
});

test("a legacy null listing price uses the separately verified listing-day record", async () => {
  const older = {...record, sym:"YESBANK", scope:"recorded", listing_price:null,
    coverage:{start:"2010-01-04", end:"2026-12-29", listing:"2005-07-12"}};
  const urls = [];
  const helper = ui(async url => {
    urls.push(url);
    if (url.startsWith("/listing-prices-v3/")) return {ok:false};
    return {ok:true, json:async () => url.startsWith("/api/") ? older :
      {sym:"YESBANK", version:2, date:"2005-07-12", status:"ready", price:65.9}};
  });
  const result = await helper.load("YESBANK");
  assert.equal(result.listing_price.price, 65.9);
  assert.equal(result.coverage.start, "2010-01-04");
  assert.equal(result.scope, "recorded");
  assert.deepEqual(urls, ["/api/research/extremes?sym=YESBANK", "/listing-prices-v3/YESBANK.json", "/listing-prices/YESBANK.json"]);
  assert.match(helper.render(result), /Listing price<b>₹65\.90/);
});

test("archive fallbacks reject a different stock, listing date or invalid price", async () => {
  const older = {...record, listing_price:null};
  const verified = {sym:"PARAS", version:2, date:"2021-10-01", status:"ready", price:469};
  for (const listing of [{...verified,sym:"OTHER"}, {...verified,date:"2021-10-04"}, {...verified,price:0}]) {
    const helper = ui(async url => ({ok:true, json:async () => url.startsWith("/api/") ? older : listing}));
    assert.equal((await helper.load("PARAS")).listing_price, null);
  }
  assert.match(ui().render({...older,listing_price_status:"temporarily_unavailable"}), /Listing archive temporarily unavailable/);
  assert.match(ui().render({...older,listing_price_status:"not_found"}), /No verified quote in the listing week/);
  assert.match(ui().render({...older,listing_price_status:"not_found"}), /Listing price<b>Not verified/);
});

test("a later first-recorded quote is labelled with its own date and keeps the listing date", async () => {
  const data = {...record,sym:"EIHOTEL",listing_price:null,
    coverage:{listing:"1995-02-08",start:"2010-01-04",end:"2026-12-31"}};
  const quote = {sym:"EIHOTEL",version:3,status:"ready",price:400,date:"1995-02-09",
    listing_date:"1995-02-08",kind:"first_recorded_after_listing"};
  const helper = ui(async url => ({ok:true,json:async () => url.startsWith("/api/") ? data : quote}));
  const loaded = await helper.load("EIHOTEL");
  const html = helper.render(loaded);
  assert.match(html,/NSE listing date<b>8 Feb 1995/);
  assert.match(html,/First recorded price<b>₹400\.00/);
  assert.match(html,/NSE open 9 Feb 1995/);
  assert.doesNotMatch(html,/First-day NSE open/);
  for (const invalid of [{...quote,date:"1995-02-07"},{...quote,date:"1995-03-01"},{...quote,listing_date:"1995-02-01"}]) {
    const other = ui(async url => ({ok:true,json:async () => url.startsWith("/api/") ? data : invalid}));
    assert.equal((await other.load("EIHOTEL")).listing_price,null);
  }
});
