(() => {
  if (window.PriceExtremes) return;
  const cash = new Intl.NumberFormat("en-IN", {style:"currency", currency:"INR"});
  const date = value => {
    if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return "Date unavailable";
    const parsed = new Date(value + "T00:00:00Z");
    if (!Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== value) return "Date unavailable";
    return parsed.toLocaleDateString("en-IN", {
      timeZone:"UTC", day:"numeric", month:"short", year:"numeric"
    });
  };
  function render(data) {
    const ready = data?.status === "ready";
    const full = ready && data.scope === "all_time";
    const tile = (key, label) => {
      const r = data?.[key];
      const valid = ready && Number.isFinite(r?.price) && r.price > 0;
      return "<div>" + label + "<b>" + (valid ? cash.format(r.price) : "—") +
        "</b><span>" + (valid ? "Last reached " + date(r.date) : data ? "History unavailable" : "Loading history…") + "</span></div>";
    };
    const detail = ready ? "High/low split/bonus adjusted · Completed daily history " + date(data.coverage?.start) + " – " + date(data.coverage?.end) +
      (full ? " · From listing" : " · Full listing history unavailable") : "";
    const listed = ready ? date(data.coverage?.listing) : data ? "Unavailable" : "Loading…";
    const opening = data?.listing_price;
    const validOpen = ready && Number.isFinite(opening?.price) && opening.price > 0 &&
      opening.date === data.coverage?.listing && date(opening.date) !== "Date unavailable";
    const missingOpen = data?.listing_price_status === "temporarily_unavailable" ? "Listing archive temporarily unavailable" :
      data?.listing_price_status === "not_found" ? "No listing-day trading record found" : "Listing-day price unavailable";
    // All labels and notes are produced here, without inserting provider text.
    return '<div class="rp-kv">' + tile("high", full || !ready ? "All-time high" : "Recorded high") +
      tile("low", full || !ready ? "All-time low" : "Recorded low") +
      '<div>NSE listing date<b>' + listed + "</b></div>" +
      "<div>Listing price<b>" + (validOpen ? cash.format(opening.price) : "—") + "</b><span>" +
      (validOpen ? "First-day NSE open · original" : ready ? missingOpen : data ? "History unavailable" : "Loading history…") + "</span></div></div>" +
      (detail ? '<div class="muted" style="font-size:10px;margin:4px 0 6px">' + detail + "</div>" : "");
  }
  async function withListingPrice(data, sym) {
    if (Number.isFinite(data.listing_price?.price) && data.listing_price.price > 0 &&
        data.listing_price.date === data.coverage?.listing) return data;
    try {
      const response = await fetch("/listing-prices/" + encodeURIComponent(sym) + ".json",
        {cache:"no-store", signal:AbortSignal.timeout(5000)});
      if (!response.ok) return data;
      const listing = await response.json();
      if (listing.sym !== sym || listing.version !== 2 || listing.date !== data.coverage?.listing ||
          date(listing.date) === "Date unavailable") return data;
      if (listing.status === "ready" && Number.isFinite(listing.price) && listing.price > 0) {
        return {...data, listing_price:{price:listing.price, date:listing.date}, listing_price_status:"ready"};
      }
      if (["not_found", "temporarily_unavailable"].includes(listing.status)) {
        return {...data, listing_price_status:listing.status};
      }
    } catch {}
    return data;
  }
  async function load(sym) {
    for (const url of ["/api/research/extremes?sym=" + encodeURIComponent(sym),
                       "/price-extremes/" + encodeURIComponent(sym) + ".json"]) {
      try {
        const response = await fetch(url, {cache:"no-store", signal:AbortSignal.timeout(90000)});
        if (!response.ok) continue;
        const data = await response.json();
        if (data.sym === sym && data.status === "ready") return withListingPrice(data, sym);
      } catch {}
    }
    return {sym, status:"unavailable"};
  }
  window.PriceExtremes = Object.freeze({render, load});
})();
