"""Build a dependency-free beginner handbook PDF for Market Lab."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "Market-Lab-Beginner-Handbook.pdf"

PAGES = [
    ("Market Lab\nBeginner Handbook", [
        "A plain-language guide to reading the dashboard, opening a stock chart,\nunderstanding strategies, and interpreting backtests.",
        "Version: 17 December 2026",
        "Market Lab is educational software. It computes technical screens and historical simulations from public data. A signal is a rule result, not a guaranteed outcome.",
    ], None),
    ("1. What Market Lab does", [
        "Market Lab combines four views in one browser page.",
        "Smart Money shows what stocks and indices are doing today. Green means the move is up from the session open. Red means the move is down.",
        "Sector Map compares sectors with the Nifty and lets you drill into a sector or a stock.",
        "Stock Chart shows candles, technical layers, company research, and historical strategy trades.",
        "Swing Lab tests daily swing strategies and shows the radar, historical results, and leaderboard.",
        "Start with the question you have. Use Smart Money for today, Sector Map for groups of stocks, and Swing Lab for rules and backtests.",
    ], "docs/smart-money.jpg"),
    ("2. Install and start the application", [
        "The browser version is the main application. Open Terminal, move into the market-lab folder, and run the project's start command from the README. The service opens a local address such as http://localhost:8810.",
        "The first start may take longer because the application reads cached candles and starts background refresh tasks. The dashboard remains on your computer and the calculations run locally.",
        "The Mac app is a native window around the same local service. It can use the cached universe when NSE or DNS is temporarily unavailable. The browser service is easier to diagnose because its address and API responses are visible.",
        "If a screen says Loading, check that the Python service is still running and that the browser address uses the same port printed by the application. Do not start several copies on the same port.",
    ], None),
    ("3. Data, dates, and refresh timing", [
        "Market Lab reads public market data and stores local cache files. Daily swing research uses completed daily candles. Intraday screens use smaller candles and can be delayed or unavailable outside the trading session.",
        "The date shown beside a screen is the data date, not necessarily the current clock time. Smart Money shows live or delayed session information. The swing radar uses the latest completed daily session.",
        "Prices can be delayed. The screen labels the delay when it knows it. Company research comes from public filings and market classifications and can refresh separately from prices.",
        "A stock chart can show fewer old trades than the backtest because the visible chart has a limited candle range. The trade list still tells you when a trade is older than the visible candles.",
        "Always check the displayed as-of date before interpreting a signal.",
    ], None),
    ("4. Smart Money screen", [
        "The three large areas are the index cards, the market-move chart, and the stock waterfall.",
        "Index cards show Nifty, Bank Nifty, and Sensex context. BOS means break of structure. Liquidity and displacement describe where price moved relative to a normal day.",
        "The lines show every tracked stock from the open. Hovering a line, tile, or sector follows that stock. Clicking opens its chart.",
        "Use this screen to form a question such as which stocks are unusually strong today. Do not treat the strongest tile as a buy instruction.",
        "The chart opens with a daily stock view. Use the layer buttons to show structure, fair value gaps, order blocks, liquidity, VWAP, and swing trades.",
    ], "docs/smart-money.jpg"),
    ("5. Sector Map screen", [
        "Each bubble represents a sector. A higher bubble means a stronger move over the selected period. The glowing Nifty line is the market comparison.",
        "Choose today, week, month, or another available horizon. Click a sector to see its members, strength, and related headlines.",
        "Inside a sector, compare stocks with their sector and the Nifty. A stock can rise while still lagging its sector.",
        "This screen helps narrow a broad market into a group worth studying. It does not replace checking the individual stock chart.",
    ], "docs/sector-map.jpg"),
    ("6. Stock chart controls and layers", [
        "A candle summarizes one time period. The body shows open and close. The wick shows the high and low. Green usually means the close was above the open, and red means the reverse.",
        "The time buttons change the candle period. Use daily candles for swing strategies. Intraday candles are for short-term study and have different data quality and timing.",
        "The Trades button loads the selected strategy's historical entries and exits. Blue markers are entries. Exit markers show the result in R, where 1R is the original risk between entry and stop.",
        "The shaded risk and reward area shows the entry, stop, and target. A historical trade can lose even when the chart later rises because the rule exited at its stop or time limit.",
        "The strategy picker can rank up to five eligible rules for the current stock. Each rule is evaluated on the same stock data and requires a minimum sample before it is ranked.",
    ], "docs/swing-chart-handbook.jpg"),
    ("7. Strategy picker and stock-specific ranking", [
        "Open the strategy control on a stock chart to see the strategies available to the daily swing system. The stock-specific ranking can show up to five eligible rules.",
        "A rank is based on that stock's own historical trades after costs. It is not the same as the overall leaderboard rank. The ranking requires a minimum number of closed trades and uses a consistent comparison exit.",
        "Use the selected strategy name, exit rule, trade count, average R, win rate, and total R together. A green result with a small sample is weak evidence.",
        "When a radar row is opened, the chart receives the exact strategy and exit from that row. The chart trade markers and risk/reward boxes therefore describe that rule.",
    ], "docs/swing-chart.png"),
    ("8. Beginner walkthrough: follow one VCP setup", [
        "1. Open a stock chart and switch to D for daily candles. Check the data-through date. If the data is old, update it before reading the setup.",
        "2. Open Trades and choose the starred VCP tightening break. The star means VCP uses its Nifty 200-day market filter. Check that Nifty is above its 200-day average.",
        "3. Read the setup state. FORMING means the pattern is getting close and has not triggered. SIGNAL means the completed daily candle triggered the rule and the simulation is waiting for the next session's opening price. OPEN means a simulated entry exists. CLOSED means that simulation exited.",
        "4. For FORMING, read the trigger and distance. For SIGNAL or OPEN, read the entry, initial stop, and target if shown. These levels come from the rule. They are not a promise about where price will go.",
        "5. Open the Top 5 button to compare this stock's own eligible strategies. The rank, average net R, win rate, and trade count summarize past simulated trades using a common 3R or 40-session exit. VCP being present or ranked first does not tell you what its next trade will do.",
        "6. Open the OPEN row for its trade details. The report shows the signal date, entry date, sessions held, sessions remaining, stop, target, last completed close, and estimated return after modeled costs.",
        "7. Before making any decision, check the data date, market filter, risk per share, and your own maximum loss. Try the process in paper trading and record the result first.",
        "A strategy rank answers how that rule performed on this stock's historical sample. A live setup answers which rule conditions are true now. They are related checks, and neither predicts the next result.",
    ], "docs/swing-chart.png"),
    ("9. Swing Lab and the radar", [
        "Setup Ready means a stock is close to satisfying the VCP tightening-break rule. It is a watchlist state. The trigger has not fired yet.",
        "Triggered means the latest completed daily candle produced a signal. Open means a simulated entry happened and the position is still being tracked. Closed means the simulated exit has happened.",
        "The current VCP setup uses an uptrend, proximity to the 52-week high, a tight 10-day base, a breakout close, and a volume condition. The Nifty 200-day filter controls new VCP entries.",
        "The radar can also show Bull Flag and Pullback to 20 EMA after their own confirmed signals. If there is no row for one of them, that rule has no current signal in the scanned data.",
        "Setup distance, marked return, and realized return are different measurements. A pending signal has no return yet. An open return uses the latest mark. A closed return uses the simulated exit fill.",
    ], None),
    ("10. The strategy leaderboard", [
        "The leaderboard compares the 23 swing rules over historical daily data. It is a research comparison, not a list of guaranteed winners.",
        "Net per trade is the average result after the modeled delivery cost. Win percent is the fraction of closed trades that made a positive result. Average hold is the typical number of sessions held.",
        "Training and holdout columns separate the period used to select an exit from later observations. A strategy that performs well in both periods deserves more attention than one that only wins in training.",
        "A strategy with a high return and very few trades is uncertain. Read the trade count, holdout result, drawdown, and the current setup together.",
        "Bull Flag can rank highly in the leaderboard while showing no current radar row. Historical quality and a current signal are separate questions.",
    ], None),
    ("11. Research note and company context", [
        "The research panel explains what the company does, recent reported results, margins, valuation relative to its sector, peers, economic drivers, and a strengths/weaknesses view.",
        "Use the research note to understand the business behind the ticker. Technical rules describe price behavior. They do not explain every company event or risk.",
        "Quarterly numbers can be reported at different times. Read the dates shown in the panel and open the original filing when a figure matters to your decision.",
    ], "docs/research-note-handbook.jpg"),
    ("12. All strategy families in the app", [
        "The strategy picker contains breakout rules, pullback rules, momentum and moving-average rules, mean-reversion rules, candlestick rules, gap rules, volatility rules, and market-structure rules.",
        "Examples include 20-day and 55-day breakouts, 52-week high with volume, pullbacks to the 20 EMA or 50 SMA, RSI(2) dip, three down days in an uptrend, Bollinger breakdown, volatility squeeze, NR7, inside-day breakout, Bull Flag, Golden Cross, MACD cross, Supertrend flip, ADX dip-buy, bullish engulfing, hammer, pocket pivot, earnings-style gap, VCP, and relative-strength dip-buy.",
        "The overall leaderboard evaluates all available swing rules. The live radar is intentionally narrower so it can explain a current setup. VCP is the default setup-ready scanner. Bull Flag and Pullback to 20 EMA appear in the simulations list when their own confirmed signals exist.",
        "A rule name describes a condition. It does not mean the stock will continue in the expected direction. Open the chart and inspect the actual historical markers.",
    ], None),
    ("13. Intraday and swing modes", [
        "Swing mode uses daily candles and usually holds for several sessions. Its examples use a trigger, a stop, a target, and a maximum holding period.",
        "Intraday mode uses smaller candles, opening ranges, volume checks, market hours, and end-of-day exits. It is a different test from the daily swing system.",
        "A daily swing result cannot validate an intraday result. Choose the timeframe first, then use the rules and data that belong to that timeframe.",
    ], None),
    ("13. How to interpret a backtest", [
        "A backtest replays the rule candle by candle. It enters only when the rule condition is confirmed and exits when the stop, target, trailing rule, or time limit is reached.",
        "The app models delivery costs in swing results. Open gaps are handled at the open. When stop and target are both reached in the same candle, the conservative stop priority is used.",
        "Look for enough trades, stable results across years, holdout performance, manageable drawdown, and a setup that still makes sense today.",
        "Backtests have limitations. Historical stock lists can contain survivorship bias, public data can be delayed or corrected, and a real order can receive a different price from a simulated fill.",
    ], None),
    ("14. Beginner checklist before trusting a result", [
        "Confirm the symbol and timeframe.",
        "Confirm the candle date and whether it is complete.",
        "Read the exact strategy and exit shown on the chart.",
        "Check the number of closed trades and the holdout result.",
        "Read the stop and target in rupees and in R.",
        "Check the maximum drawdown and losing streak in the historical results.",
        "Compare the stock with its sector and with the Nifty.",
        "Record the observation in a paper journal before taking any action.",
    ], None),
    ("15. Troubleshooting", [
        "Blank dashboard - confirm the local Python service is running and refresh the browser after it is ready.",
        "No Bull Flag or 20 EMA rows - the strategy may have no confirmed signal in the current daily session. Switch the radar filter to all strategies and read the simulation list.",
        "No historical trades - the stock may not have enough cached daily history or the chosen rule may have no eligible trades for that stock.",
        "Chart markers do not appear - select Show swing trades, confirm the strategy name, and check whether the marker is older than the visible candle range.",
        "Numbers differ after a refresh - the latest completed candle or corrected public data may have changed. Compare the displayed as-of date before comparing results.",
    ], None),
    ("16. Filter and control map", [
        "Market filter - the Nifty 200-day average filter allows or blocks new VCP entries. Existing simulations can remain visible when the filter later turns off.",
        "Radar strategy filter - All shows VCP, Bull Flag, and Pullback to 20 EMA rows when those rules have confirmed signals. VCP only shows the default candidate rows.",
        "Distance filter - Setup Ready can be sorted from closest to trigger to farthest from trigger. This measures how much price must move before the rule fires.",
        "Return filter - Triggered, open, and closed simulations can be sorted by return from high to low or low to high. Pending signals have no return yet.",
        "Historical return filter - the stock history list sorts average net return per closed trade. Read the trade count and win rate beside it.",
        "Timeframe filter - daily candles belong to swing research. One-minute, five-minute, fifteen-minute, and hourly candles belong to intraday study.",
        "Layer controls - Order Block, Fair Value Gap, Structure, Liquidity, VWAP, and Trades can be switched on or off. Each layer answers a different chart question.",
        "Exit filter - the chart can use the default exit or a selected target, trailing, or time-based exit. Compare like with like when reading results.",
    ], None),
    ("18. A safe beginner workflow", [
        "1. Open Sector Map and identify a sector that is stronger than the Nifty over your chosen period.",
        "2. Open a stock and read the business research note before looking at the signal.",
        "3. Open the daily chart and select the strategy that actually produced the row.",
        "4. Check the entry, stop, target, number of historical trades, average R, and exit reason.",
        "5. Read the leaderboard's holdout results and drawdown. Do not choose only from the highest percentage.",
        "6. Treat a setup-ready row as a watch item. Wait for the rule's trigger and confirm the data date.",
        "7. Keep a written paper-trading journal before risking money.",
    ], None),
    ("19. Terms in plain English", [
        "Backtest - replaying a fixed rule over past candles to see what would have happened.",
        "Candle - one period of open, high, low, and close prices.",
        "Entry - the price and time at which a simulated trade begins.",
        "Stop - the rule's loss-control level.",
        "Target - the planned profit level. In this swing research, many comparisons use 3R.",
        "R - the initial risk per trade. A result of +2R made twice the initial risk before costs and a result of -1R lost the initial risk.",
        "Win rate - the percentage of closed trades with a positive result.",
        "Drawdown - the fall from a previous account peak during a historical simulation.",
        "Relative strength - how strongly a stock moved compared with the Nifty over the selected lookback.",
        "Completed candle - a candle whose period has ended. The app excludes unfinished candles from historical rules.",
    ], None),
]

def jpg_size(data):
    i = 2
    while i < len(data) - 9:
        if data[i] != 0xFF:
            i += 1; continue
        marker = data[i + 1]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            return int.from_bytes(data[i+5:i+7], "big"), int.from_bytes(data[i+7:i+9], "big")
        if marker == 0xD9: break
        length = int.from_bytes(data[i+2:i+4], "big")
        i += 2 + length
    return 1, 1

def wrap(text, width=88):
    out=[]
    for para in text.split("\n"):
        words=para.split(); line=""
        for word in words:
            if len(line)+len(word)+1 > width and line:
                out.append(line); line=word
            else: line=(line+" "+word).strip()
        out.append(line)
    return out

objects=[]
def obj(body): objects.append(body); return len(objects)

pages=[]; image_objects={}
for title, paragraphs, image in PAGES:
    lines=[title.upper(), ""]
    for p in paragraphs: lines += wrap(p); lines.append("")
    pages.append((lines, image))

for _, image in pages:
    if image and image.endswith(".jpg"):
        data=(ROOT/image).read_bytes(); w,h=jpg_size(data)
        image_objects[image]=obj(f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length {len(data)} >>\nstream\n".encode()+data+b"\nendstream")

font=obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
page_ids=[]; content_ids=[]
pages_obj=obj(b"")
for lines,image in pages:
    commands=["BT /F1 22 Tf 54 748 Td 28 TL"]
    first=True
    for line_no, line in enumerate(lines):
        safe=line.replace("\\","\\\\").replace("(","\\(").replace(")","\\)")
        if line_no == 0:
            commands.append(f"({safe}) Tj")
            commands.append("/F1 11 Tf 16 TL")
        else:
            commands.append(f"T* ({safe}) Tj")
        first=False
    commands.append("ET")
    if image and image in image_objects:
        commands += ["q 500 0 0 230 54 70 cm /Im1 Do Q"]
    stream="\n".join(commands).encode()
    content_ids.append(obj(f"<< /Length {len(stream)} >>\nstream\n".encode()+stream+b"\nendstream"))
for i, (_,image) in enumerate(pages):
    xobj=f" /XObject << /Im1 {image_objects[image]} 0 R >>" if image and image in image_objects else ""
    page_ids.append(obj(f"<< /Type /Page /Parent {pages_obj} 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 {font} 0 R >>{xobj} >> /Contents {content_ids[i]} 0 R >>".encode()))
objects[pages_obj-1]=(f"<< /Type /Pages /Kids [{' '.join(str(x)+' 0 R' for x in page_ids)}] /Count {len(page_ids)} >>").encode()
catalog=obj(f"<< /Type /Catalog /Pages {pages_obj} 0 R >>".encode())

with OUT.open("wb") as f:
    f.write(b"%PDF-1.4\n")
    offsets=[0]
    for n,body in enumerate(objects,1):
        offsets.append(f.tell()); f.write(f"{n} 0 obj\n".encode()); f.write(body); f.write(b"\nendobj\n")
    start=f.tell(); f.write(f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode())
    for off in offsets[1:]: f.write(f"{off:010d} 00000 n \n".encode())
    f.write(f"trailer\n<< /Size {len(objects)+1} /Root {catalog} 0 R >>\nstartxref\n{start}\n%%EOF\n".encode())
print(OUT)
