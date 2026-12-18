"""Generate offline Smart Money and Sector Map pages from local chart API responses."""
import json
import re
from pathlib import Path
from unittest.mock import patch
from test_cached_stock_ranking import CachedStockRankingTest, swing_live, bars

api = CachedStockRankingTest()
cases = {}
with patch.object(swing_live, "_refresh"):
    for symbol in ("IGIL", "GROWW", "SONACOMS", "STLTECH", "MAHACOAL"):
        d = bars.load(symbol, "1d")
        result = api.chart(symbol)
        candles = [dict(time=int(t.timestamp()), **{k:float(row[k]) for k in ["open","high","low","close","volume"]})
                   for t,row in d.iterrows()]
        cases[symbol] = dict(trade=result, chart=dict(sym=symbol, tf="1d", candles=candles,
                            ltp=candles[-1]["close"], prev=candles[-2]["close"]))
for page, loader in (("smart","loadChartData(loadChart.sequence)"),("sector","mloadData(mload.sequence)")):
    html = Path("web",page+".html").read_text()
    html = re.sub('<link [^>]*https://[^>]+>', '', html)
    html = html.replace('src="/','src="../web/').replace('href="/','href="../web/').replace('url("/','url("../web/')
    intercept = """<script>
      const fixtures = %s;
      window.fetch = async url => {
        const u = new URL(url, "http://localhost");
        const item = fixtures[u.searchParams.get("sym")];
        if (u.pathname === "/api/lab/swing") return Response.json(%s);
        if (u.pathname === "/api/lab/trades") return Response.json(item.trade);
        if (u.pathname.endsWith("/chart")) return Response.json(item.chart);
        return new Promise(()=>{});
      };
    </script>""" % (json.dumps(cases,allow_nan=False),json.dumps(dict(list=list(swing_live.S.STRATS),exits=swing_live.EXIT_NAMES)))
    script = """<pre id="audit-result"></pre><script>
    (async () => {
      const log = document.getElementById("audit-result");
      try {
        $("modal").style.display="flex";
        MTF="1d";
        for (const [symbol,item] of Object.entries(fixtures)) {
          MSYM=symbol;
          LAY.trades=true;
          await %s;
          const host=$("open-ranked"), rows=item.trade.open_strategies || [];
          if(host.hidden || host.querySelectorAll(".open-picks button").length!==Math.min(2,rows.length)) throw Error(symbol+" pick count "+host.textContent);
          if(rows.length && !host.firstChild.textContent.includes(rows.length+" open")) throw Error(symbol+" count");
          if(item.trade.state?.state==="OPEN"){
            $("trade-content").querySelector(".open-trade-action").click();
            const dialog=$("modal").querySelector("dialog.open-trade-dialog");
            if(!dialog?.open || !dialog.textContent.includes(symbol)) throw Error(symbol+" details");
            dialog.close();
            dialog.remove();
          }
          log.textContent+=symbol+" "+host.textContent.slice(0,120)+" | ";
        }
        log.textContent+="PASS";
      } catch(e){log.textContent+="FAIL "+e.stack}
    })()</script>""" % loader
    Path("tests",page+"-offline.html").write_text(html.replace("<head>","<head>"+intercept)+script)
