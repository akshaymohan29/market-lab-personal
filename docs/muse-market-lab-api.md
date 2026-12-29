# Connect Meta Muse to Market Lab

Use Market Lab as a read-only data source for Meta's personal AI agent, Muse. The bridge shares the swing shortlist, Swing Radar, Smart Money breadth and sector moves, cached FII/DII figures, and completed daily candles. The ₹3 lakh paper account and your starred stocks each require opt-in. Market Lab runs the scans and simulations locally. [Meta Muse](https://ai.meta.com/muse/)

## Choose how Muse reaches Market Lab

| Access method | What to use |
| --- | --- |
| Personal Chrome on the same Mac | Open a local API URL in Chrome and try the read test below with the Muse extension. |
| Muse Custom Connector | Use [OAuth with the existing public client ID](#register-the-muse-custom-connector). Route HTTPS to port `8812`. Keep the bridge on `8811` and approvals on `8813` local. |

Muse runs in a cloud VM, so a request from there to `127.0.0.1` stays inside the VM. The Mac's local bridge needs a reachable HTTPS address before Muse can call it. [Meta's Muse VM documentation](https://www.meta.com/help/superintelligence/1047255454427887/)

## Try a local read in Chrome

Start Market Lab with `bash run.sh` if it is stopped. In personal Chrome on the same Mac, open [Market Lab's status JSON](http://127.0.0.1:8810/api/status). If your account has the Muse Chrome extension, open its side panel and ask it to read the `ready` and `progress` fields from that page. Meta documents browsing through personal Chrome. Treat access to local URLs as a smoke test for your extension settings. [Meta's Muse Chrome Extension instructions](https://www.meta.com/help/superintelligence/2124746764949121/)

The equivalent checks from a Terminal on the Mac are:

```bash
curl --fail --silent --show-error 'http://127.0.0.1:8810/api/status'
curl --fail --silent --show-error 'http://127.0.0.1:8810/api/data/status'
curl --fail --silent --show-error 'http://127.0.0.1:8810/api/lab/swing?catalog=1'
```

`/api/status` reports `ready`, `progress` and cached coverage. A reachable server can still be starting up. Use `/api/data/status` for the expected completed daily session and download status. Free mode is sufficient for these reads.

## Run and test the local bridge

Keep Market Lab running on `127.0.0.1:8810`. From the repository root on the Mac, generate a dedicated token and save it in your password manager. The bridge prompts for it when it starts.

```bash
.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))'
.venv/bin/python -m lab.muse_bridge
```

Use `--include-paper` if you also want to share the simulated account. Use `--include-bookmarks` to add your starred tickers to the review. A background service can pass the token through `MARKETLAB_MUSE_TOKEN` using its secret store.

In a second Terminal, run this command and enter the same token. Compare `swing.scan_session` and `swing.qualified` with **Swing Lab → Swing opportunities**.

```bash
.venv/bin/python - <<'PY'
from getpass import getpass
from urllib.request import Request, urlopen

token = getpass('Muse connector token: ')
request = Request('http://127.0.0.1:8811/v1/review',
                  headers={'Authorization': 'Bearer ' + token})
with urlopen(request, timeout=10) as response:
    print(response.read().decode())
PY
```

## API routes to give Muse

Send `Authorization: Bearer <connector token>` on each read. The bridge reuses dashboard snapshots for 30 seconds. The chart and institutional-flow views read files already cached by Market Lab.

| Route | Availability | What it returns |
| --- | --- | --- |
| `GET /v1/review` | Default | `swing` is the current swing summary. `radar` includes counts and up to eight rows each for forming setups, confirmed signals, open simulations, and recent exits. `smart_money` includes F&O breadth from the open, index quotes, sector moves, and the first five leaders and laggards. `institutional_flows` includes the latest saved FII and DII cash rows in ₹ crore with their eligible report date. `bookmarks.symbols` appears when enabled. |
| `GET /v1/market-summary` | Default | `scan_session`, `expected_session`, `status`, `scanned_at` (Unix seconds), Nifty and its 200-day average, market filter, `scanned`, `qualified` and up to four `candidates`. Candidate `rs` is 63-session performance relative to Nifty in percentage points. `volume` is a multiple of the previous 50-session average. `stop_distance_pct` is the percentage from the signal close to the proposed stop. Prices are in rupees. |
| `GET /v1/daily-chart?symbol=RELIANCE` | Default | Up to 30 cached completed daily candles with IST session dates, OHLC prices, and share volume. `as_of`, `expected_session`, and `status` describe freshness. Each request takes one stock or index symbol. |
| `GET /v1/paper-status` | `--include-paper` | `simulated`, account `status`, `as_of`, `expected_session`, allocation `split`, `equity`, `cash`, `max_drawdown`, `skipped`, queued orders, open positions and the five most recent exits. |

The swing and chart statuses are `current`, `stale` or `waiting`. Check `smart_money.as_of` for the tape snapshot time and each FII/DII row's `session` against `institutional_flows.eligible`. An unavailable section can appear alongside other data. The paper account can report `inactive` or `paused`. HTTP `400` means the chart symbol is invalid. `401` means the token is missing or invalid. `404` means the route is unavailable. `405` rejects write requests. `503` means the bridge couldn't read the requested Market Lab data.

## Register the Muse Custom Connector

If the OAuth service is already running, go straight to Muse Chat. Close any failed automatic registration dialog. Ask for a fresh REST connector using the existing public client ID. Replace `HOST` with the current tunnel hostname. The ID identifies the app and grants no access on its own. [OAuth client identifiers](https://www.rfc-editor.org/rfc/rfc6749.html#section-2.2)

> Create a new read-only REST connector called Market Lab Read. Use existing public client ID `market-lab-muse`. Skip automatic registration and omit the registration URL. API host and issuer domain are `HOST`. Use `https://HOST/oauth/authorize`, `https://HOST/oauth/token`, and `https://HOST/oauth/revoke`. Use OAuth authorization code with S256 PKCE, token endpoint auth `none`, scope `market:read`, and callback `https://agent.meta.ai/api/hatch/oauth/callback`. Show me Connect.

If Muse asks for a client ID, enter `market-lab-muse`. Leave the client secret blank. A version of Muse that insists on automatic registration may still fail. Check whether `POST /oauth/register` reached the service before changing server settings. If the tunnel counter stays unchanged during a retry, ask Muse for the network error or HTTP status. Leave the local approval page private.

For the fields below, `ISSUER` is the full HTTPS base URL without a trailing slash.

| Setting | Value |
| --- | --- |
| Provider slug | `market-lab-read` |
| Existing public client ID | `market-lab-muse` |
| Callback for this client | `https://agent.meta.ai/api/hatch/oauth/callback` |
| Authorization URL | `ISSUER/oauth/authorize` |
| Token URL | `ISSUER/oauth/token` |
| Token endpoint auth method | `none` |
| Scope | `market:read` |
| Dynamic registration URL | Omit for the existing client. Only use `ISSUER/oauth/register` for a separate dynamic registration. |
| Revocation URL | `ISSUER/oauth/revoke` |
| Discovery | `ISSUER/.well-known/oauth-authorization-server` |

Click **Connect** in Muse in the browser where you are signed in. When the authorization page shows a request number, open or refresh [local approvals](http://127.0.0.1:8813/) on the Mac. Check the callback and approve read access only if both pages show the same number. **Switch back to the tab that showed the number** and leave it open while it returns to Muse. The Mac page is for approving, checking progress and disconnecting.

If Muse says the connector is registered but has no credential, keep the existing connector. The Mac page shows which step is outstanding.

| Mac page | Next step |
| --- | --- |
| No active connection | In Muse chat, ask for a fresh Connect link for the existing `custom.market-lab-read` connector with client ID `market-lab-muse`. Open it in Muse before refreshing the Mac page. |
| Approved on this Mac | Return to the original sign-in tab. If it still shows the number, refresh that tab once. |
| Waiting for Muse | Market Lab sent the browser a redirect. Check the original tab for a prompt or error. Muse has 90 seconds to exchange the code. |
| Sign-in exchange failed or Sign-in timed out | Save just the error message from the Muse tab. Keep URLs and codes private. A timeout means the exchange did not complete in time. |
| Read access active | Market Lab issued access. Confirm that Muse can use it with the read below. |

After sign-in, ask Muse to call `GET /v1/market-summary` and report `status`, `scan_session`, and `qualified`. Compare them with **Swing Lab → Swing opportunities**. The OAuth trial also serves the review and daily chart. Bookmarks and the paper account stay private. Access lasts one hour. Restarting OAuth keeps the built-in client ID and clears dynamic registrations, approvals and tokens. Recreating a Quick Tunnel changes its hostname.

The built-in client uses only the exact callback in the table. Separate dynamic registrations can also use HTTPS callbacks under `muse.ai`, `meta.com`, and `facebook.com`. For dynamic registrations using `client_secret_basic` or `client_secret_post`, the service returns the generated credential directly to the registering client.

To run the service again, install `requirements-muse.txt` into the project environment, keep the existing bridge on port `8811`, and direct an HTTPS tunnel to port `8812`. Start `.venv/bin/python -m lab.muse_oauth --issuer https://your-hostname` with the existing bridge credential in the service environment. The approval page uses port `8813`.

### Token exchange returns HTTP 403

The browser and the Muse service make separate requests. A successful approval and an HTTP 303 on `GET /oauth/authorize` confirm the browser redirect. Check the OAuth log for `POST /oauth/token` in the next 90 seconds. If the POST is absent and the tunnel recorded no 403, the local application has no rejected request to allow. Keep the approval checks and PKCE enabled.

To check the public route without using a real code, replace `HOST` with the current issuer hostname and record the test time separately.

```bash
curl --silent --show-error --write-out '\nHTTP %{http_code}\n' \
  --data 'grant_type=authorization_code&client_id=market-lab-muse' \
  https://HOST/oauth/token
```

Expect HTTP 400 with `invalid_request` and a matching POST in Market Lab. This verifies the route from the test machine only. If Muse reports a 403 before the POST reaches Market Lab, ask support for the destination hostname, timestamp and request ID or Cloudflare Ray ID, if available. Keep sign-in URLs, request bodies and credentials private. [Cloudflare 403 guidance](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/4xx-client-error/error-403/)

If you move to a new HTTPS host, publish only the OAuth service on port `8812`. Change the local issuer, API host and every OAuth endpoint in Muse together. Keep the callback and public client ID unchanged. Verify discovery and the no-code test on the new host before starting a fresh sign-in. [Cloudflare Tunnel setup](https://developers.cloudflare.com/tunnel/get-started/) · [Tailscale Funnel setup](https://tailscale.com/docs/features/tailscale-funnel)

#### Muse support report for 23 December 2026

> My personal REST connector `custom.market-lab-read` uses authorization code with S256 PKCE and the read-only scope `market:read`. On 23 December 2026, Market Lab accepted my approval at 06:43:57 UTC and returned a 303 redirect to the Muse callback at 06:43:59 UTC. Muse reported `token exchange failed: http 403 Your request was blocked.`
>
> The OAuth service recorded no token POST from Muse during the 90-second exchange window. The local Cloudflare Quick Tunnel recorded no 403 or request error. At 06:45:10 UTC I tested the public token endpoint from my Mac without a code. That test reached Market Lab and returned the expected HTTP 400. Can you confirm the destination hostname and path Muse used, whether its outbound request was allowed, and the response request ID or Cloudflare Ray ID if available? Please omit credentials and request bodies.

### Bearer-token setup for local testing

1. Point your HTTPS tunnel or reverse proxy at `http://127.0.0.1:8811`. Forward the `Authorization` header. Keep the dashboard on port `8810` local. Market Lab, the bridge and the tunnel need to be running when Muse reads the feed.
2. Open Muse and ask it to create a **Custom Connector** using the brief below. Provide the HTTPS base URL, routes and field descriptions. Use Muse's authorization flow and Secure Credentials Store for the token. Manage access under **Settings → Connectors**. [Meta's Custom Connector instructions](https://www.meta.com/en-gb/help/superintelligence/1687253048996149/)
3. Ask for the latest completed swing scan and compare the session and counts with the dashboard. If you enabled the paper route, compare its queued orders and open positions as separate groups. The swing scan normally runs around **4 PM IST**. Use the returned session date and freshness status for any after-close summary.

For a one-time test, Cloudflare Quick Tunnel can give an installed `cloudflared` client a temporary HTTPS URL. Run `cloudflared tunnel --url http://127.0.0.1:8811` once the bridge is running and use the printed URL as the connector base. The bridge still requires its token. The URL changes when you start a new Quick Tunnel. [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)

### Brief to paste into Muse

> Create a read-only Custom Connector named Market Lab using the HTTPS base URL I provide. Use `GET /v1/review` for the latest swing shortlist, Radar, market breadth, sectors and FII/DII context. Use `GET /v1/daily-chart?symbol=SYMBOL` for a candidate's completed daily candles. If I enable `GET /v1/paper-status`, report queued orders, open positions and recent exits separately and label them as simulated. Flag stale data and request the bearer token through the secure credential setup.

### Ask Muse to review swing stocks

> Read the latest Market Lab review and give me up to two stocks to watch for paper trading. Start with the swing scan date and the total that qualified. Read the completed daily charts for the shortlisted stocks. Use market breadth and sector moves as context and date any FII/DII figures you mention. If the swing summary is stale or waiting, the market filter is off, or there are no usable candidates, say why you're sitting out. For each pick, show the signal close, proposed stop, percentage to that stop, relative strength versus Nifty, volume multiple, and one reason you picked it. Flag concentration if two picks share a sector. Call out missing data. Treat the signal close as a reference and leave entries to the paper simulator.

Check the first review against **Swing Lab → Swing opportunities**. The connector only sees the first four candidates even if more stocks qualified. Once the first review matches the dashboard, use the same prompt after the daily scan.

## Market Lab's internal API routes

These routes are for development and local troubleshooting on port `8810`. The bridge reads `/api/lab/swing`, `/api/sm/live?paths=0`, and, when enabled, `/api/stock-bookmarks`.

| Purpose | Method and route | Fields to read |
| --- | --- | --- |
| Health and startup | `GET /api/status` | `ready`, `progress`, `time` |
| Market session and data freshness | `GET /api/data/status` | `market.status`, `market.session`, `market.expected_daily`, `market.now` |
| Market breadth and intraday movers | `GET /api/sm/live?paths=0` | `time`, `market`, `last_session`, `indices`, `sectors`, `bull`, `bear` and selected fields from `stocks` |
| Swing Radar and historical summary | `GET /api/lab/swing` | `live.session`, `live.time`, `live.mkt_up`, `live.forming`, `live.signals`, `live.open`, `live.recent` and `radar_context.expected_daily` |
| Breakout shortlist and paper-account status | `GET /api/lab/swing` | `live.opportunities.session`, `scanned`, `qualified` and `rows`. The ₹3 lakh ledger is `live.opportunities.compound.book`. The separate ₹1 lakh withdrawal ledger is `live.opportunities.book`. |
| Swing strategy and exit names | `GET /api/lab/swing?catalog=1` | `list` and `exits`. Use these values to populate strategy and exit choices. |
| Stock symbol lookup | `GET /api/search?q=RELIANCE&type=stock` | Array of matches with `sym`, `name`, `type` and the available `pct` |
| Saved tickers | `GET /api/stock-bookmarks` | `symbols`. Use this optional route for a bookmark-filtered view. |

For a stock summary, start with `stocks[].sym`, `name`, `sector`, `ltp`, `pct` and `from_open`. `pct` is the move from the previous close, and `from_open` is the move from the session open. Both are already percentages. Quote freshness depends on the selected feed and the last successful refresh.

For a per-stock trade drill-down, use `GET /api/lab/trades?sym=RELIANCE&tf=1d&strat=candidate&exit=rr3_40`. Read `as_of`, `history_stale`, `state`, `trades`, `summary` and `top_strategies`. Each open or closed swing trade can include `price_path` as `[date, price]` pairs from entry session through the latest mark or simulated exit. Prices are in rupees. `trade.pct` is the simulated return after modeled costs. Use the stock's daily chart for this swing history. A chart or trade-history request can fetch provider data when the cache is behind, so run these calls on demand.

FII/DII has a separate `POST /api/sm/institutional-flows` route with a JSON body of `{}`. The dashboard uses it to refresh the report. The connector reads the saved report and dates figures using `eligible` and each row's `session`. The cash amounts are in ₹ crore. Today's session becomes eligible at 18:30 IST.

## Interpret the paper account

Read the ₹3 lakh account from `live.opportunities.compound.book`. Use `as_of`, `initial`, `split`, `cash`, `equity`, `max_drawdown`, `pending`, `held`, `exits`, `skipped` and `monthly`.

| Field | Interpretation |
| --- | --- |
| `live.opportunities.rows` | A preview of top candidates from the scan. `qualified` is the full count and can exceed the preview length. |
| `book.pending` | Orders queued for a simulated entry at the next open. The next completed daily candle lets Market Lab check the fill. |
| `book.held` | Open paper positions keyed by stock symbol. Use their saved entry, share count, stop, target and mark. |
| `book.exits` | Closed paper trades. Read the exit reason and net modeled P&L. |
| `book.equity`, `book.cash`, `book.monthly` | Rupee values. Equity includes marked positions. Each monthly value is the last recorded equity for that month. |
| `book.max_drawdown` | Peak-to-trough decline expressed as a fraction. Multiply by 100 for display as a percentage. |

The server normally runs the swing scan around **4 PM IST**. Compare `live.session` with `radar_context.expected_daily` before describing results as current. Check `book.as_of` separately for the paper account. During market hours the latest completed session can be the previous trading day. Report the session date and label paper activity as simulated. A missing `live` can mean the first scan is still running. A missing `book` can mean the account is inactive or paused. If a wrapper includes an `error`, show it alongside the status.

Radar's alert history lives in the browser. Use the latest scan and ledger fields to summarize events in Muse. If Muse keeps its own alert history, deduplicate events using the account or strategy, symbol, event type and session.

The [README](../README.md#session-handoff) records the latest working state. The [Swing opportunities notes](swing-opportunities.md) explain the simulator's rules and research limits.
