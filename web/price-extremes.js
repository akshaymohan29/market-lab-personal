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
  const validListing = (opening, listed) => {
    if (!Number.isFinite(opening?.price) || opening.price <= 0 || date(listed) === "Date unavailable" ||
        date(opening.date) === "Date unavailable") return false;
    if (opening.date === listed) return true;
    const gap = (Date.parse(opening.date) - Date.parse(listed)) / 86400000;
    return opening.kind === "first_recorded_after_listing" && opening.listing_date === listed && gap > 0 && gap <= 7;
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
    const validOpen = ready && validListing(opening, data.coverage?.listing);
    const laterOpen = validOpen && opening.date !== data.coverage?.listing;
    const missingOpen = data?.listing_price_status === "temporarily_unavailable" ? "Listing archive temporarily unavailable" :
      data?.listing_price_status === "not_found" ? "No verified quote in the listing week" : "Listing-day price unavailable";
    // All labels and notes are produced here, without inserting provider text.
    return '<div class="rp-kv">' + tile("high", full || !ready ? "All-time high" : "Recorded high") +
      tile("low", full || !ready ? "All-time low" : "Recorded low") +
      '<div>NSE listing date<b>' + listed + "</b></div>" +
      "<div>" + (laterOpen ? "First recorded price" : "Listing price") + "<b>" + (validOpen ? cash.format(opening.price) : ready ? "Not verified" : "—") + "</b><span>" +
      (laterOpen ? "NSE open " + date(opening.date) + " · original" : validOpen ? "First-day NSE open · original" : ready ? missingOpen : data ? "History unavailable" : "Loading history…") + "</span></div></div>" +
      (detail ? '<div class="muted" style="font-size:10px;margin:4px 0 6px">' + detail + "</div>" : "");
  }
  async function withListingPrice(data, sym) {
    if (validListing(data.listing_price, data.coverage?.listing)) return data;
    for (const directory of ["/listing-prices-v3/", "/listing-prices/"]) {
      try {
        const response = await fetch(directory + encodeURIComponent(sym) + ".json",
          {cache:"no-store", signal:AbortSignal.timeout(5000)});
        if (!response.ok) continue;
        const listing = await response.json();
        if (listing.sym !== sym || ![2, 3].includes(listing.version) ||
            (listing.listing_date || listing.date) !== data.coverage?.listing) continue;
        if (listing.status === "ready" && validListing(listing, data.coverage?.listing)) {
          const opening = {price:listing.price, date:listing.date};
          if (listing.kind) Object.assign(opening, {kind:listing.kind, listing_date:listing.listing_date});
          return {...data, listing_price:opening, listing_price_status:"ready"};
        }
        if (["not_found", "temporarily_unavailable"].includes(listing.status)) {
          return {...data, listing_price_status:listing.status};
        }
      } catch {}
    }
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
