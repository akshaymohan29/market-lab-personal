// Work in paise. Round the value of the entire holding, never the displayed
// price per share. The saved debit already includes the round-trip reserve.
function paperPerformance(book, initial) {
  const paise = value => Math.round(Number((value * 100).toPrecision(15)));
  function trade(p) {
    const invested = paise(p.entry * p.qty);
    const cost = paise(p.debit) - invested;
    // A stop or target can fill at a different price from that day's close.
    const net = p.closed ? paise(p.pnl) : paise(p.mark * p.qty) - paise(p.debit);
    return {position:p, invested, cost, net, gross:net + cost, value:net + paise(p.debit)};
  }
  const open = Object.values(book.held).map(trade);
  const closed = book.exits.map(trade).reverse();
  const trades = [...open, ...closed];
  const cost = trades.reduce((sum, t) => sum + t.cost, 0);
  const gross = trades.reduce((sum, t) => sum + t.gross, 0);
  const unrealised = open.reduce((sum, t) => sum + t.net, 0);
  const realised = paise(book.realized);
  const net = paise(book.equity) + paise(book.withdrawn) - paise(initial);
  const reconciled = gross - cost === net && unrealised + realised === net;
  // A percentage split is easy to misread when some trades offset others.
  if (reconciled && trades.length > 1 && trades.every(t => t.net * net > 0)) {
    for (const t of open) t.share = Math.abs(t.net / net) * 100;
  }
  const days = Object.entries(book.daily || {}).sort(([a], [b]) => a.localeCompare(b));
  const daily = days.map(([date, total], i) => {
    const previous = i && Number.isFinite(days[i - 1][1]) ? paise(days[i - 1][1]) : null;
    const value = Number.isFinite(total) ? paise(total) : null;
    const change = value !== null && previous !== null ? value - previous : null;
    const changePct = change !== null && previous > 0 ? change * 100 / previous : null;
    return {date, value, change, changePct, net:value === null ? null : value - paise(initial)};
  }).reverse();
  return {open, closed, cost, gross, unrealised, realised, net, reconciled, daily};
}

if (typeof module !== "undefined") module.exports = paperPerformance;
