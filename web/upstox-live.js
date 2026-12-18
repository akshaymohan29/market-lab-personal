// The browser talks only to Market Lab. Broker credentials stay on the server.
const UpstoxLive = (() => {
  let status = null;
  let pending = null;
  const listeners = new Set();
  const warned = new Set();
  const price = new Intl.NumberFormat("en-IN", {style:"currency", currency:"INR"});
  const clock = new Intl.DateTimeFormat("en-IN", {
    timeZone:"Asia/Kolkata", day:"numeric", month:"short", hour:"2-digit", minute:"2-digit", second:"2-digit"
  });

  async function api(path, data, keepalive = false) {
    const res = await fetch("/api/upstox/" + path, {
      cache:"no-store", signal:AbortSignal.timeout(8000), keepalive,
      ...(data ? {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(data)} : {})
    });
    const result = await res.json();
    if (!res.ok) throw Error(result.error || "Upstox controls unavailable.");
    return result;
  }

  function accept(result) {
    status = result;
    const policy = result.usage?.policy;
    const banner = document.getElementById("upstox-budget-banner");
    if (banner) banner.hidden = !policy?.stopped;
    if (policy?.stopped && !warned.has(policy.day)) {
      warned.add(policy.day);
      const show = () => {
        const key = "marketlab.upstox.stop." + policy.day;
        try {
          if (localStorage.getItem(key)) return;
          localStorage.setItem(key, "1");
        } catch {}
        window.marketLabUpdates.notify(
          `Upstox paused at the 80% cutoff (${policy.today}/${policy.budget} requests used). Resumes after midnight IST.`,
          true, window.showDataPanel ? {label:"View usage", action:window.showDataPanel} : null);
      };
      if (navigator.locks) navigator.locks.request("marketlab.upstox.stop", show).catch(show);
      else show();
    }
    for (const render of listeners) render(result);
  }

  function refresh() {
    if (!pending) pending = api("status").then(accept).catch(() => {}).finally(() => { pending = null; });
    return pending;
  }

  function listen(render) {
    listeners.add(render);
    if (status) render(status);
  }

  function usage(result) {
    const info = result.usage;
    if (!info) return result.detail || "Local usage unavailable.";
    const p = info.policy;
    if (!p) return `${info.today} requests today · Automatic stop at ${info.defaultStopAt ?? Math.floor(info.dailyLimit * 0.8)} when enabled`;
    return `${p.today} / ${p.budget} local requests today · Stops at ${p.stopAt}${p.stopped ? " · Paused until midnight IST" : ""}`;
  }

  function quoteText(q) {
    if (!q) return "Waiting for a trade";
    const age = Math.max(0, Math.floor(Date.now() / 1000 - q.time));
    return `${price.format(q.ltp)} · ${clock.format(q.time * 1000)} IST${age > 120 ? " · Last trade over 2 min ago" : ""}`;
  }

  function settings(section) {
    const $ = id => section.querySelector("#" + id);
    const form = $("upstox-settings");
    let dirty = false, saving = false;
    form.oninput = () => { dirty = true; };
    listen(result => {
      $("upstox-configured").textContent = result.configured ? "Token loaded on server" : "Token required · see README setup";
      $("upstox-usage").textContent = usage(result);
      $("upstox-state").textContent = result.state === "streaming" ? "Feed connected. " + result.detail : result.detail;
      if (!dirty && !saving) {
        $("upstox-enabled").checked = result.settings.enabled;
        $("upstox-pinned").value = result.settings.pinned.join(", ");
      }
      const list = $("upstox-watched");
      list.replaceChildren(...result.settings.pinned.map(sym => {
        const row = document.createElement("li");
        const q = result.quotes[sym];
        row.textContent = sym + " · " + (q ? quoteText(q) : result.state === "streaming" ? "Waiting for a trade" : "Waiting for feed");
        return row;
      }));
    });
    form.onsubmit = async event => {
      event.preventDefault();
      if (saving) return;
      saving = true;
      const button = form.querySelector("button");
      button.disabled = true;
      const note = $("upstox-note");
      note.textContent = "Saving…";
      try {
        const result = await api("settings", {
          enabled:$("upstox-enabled").checked,
          pinned:$("upstox-pinned").value.split(",").map(s => s.trim().toUpperCase()).filter(Boolean)
        });
        saving = dirty = false;
        accept(result);
        note.textContent = "Settings saved.";
      } catch (e) {
        note.textContent = e.message;
      } finally {
        saving = false;
        button.disabled = false;
      }
    };
  }

  function chart(options) {
    const {button, panel, history, oldPrice, container, zones, indicators, layers, syncLayers,
           pin, note, meter, symbol, visible} = options;
    const client = crypto.randomUUID();
    let selected = null, active = false, canvas, candles, vwap, version, firstCandle, read = null;
    let generation = 0, lastLease = 0, chartData, busy = false;
    let priceLines = [], zoneFrame;
    let leaseQueue = Promise.resolve();
    const eligible = sym => /^[A-Z0-9][A-Z0-9&_-]{0,23}$/.test(sym || "") && !options.isIndex(sym);
    const ready = result => result?.configured && result.settings.enabled;
    const layerButtons = [["ob", "Order block"], ["fvg", "Fair value gaps"], ["structure", "Structure"],
                          ["liquidity", "Liquidity"], ["vwap", "VWAP"]].map(([key, label]) => {
      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = "mbtn";
      toggle.dataset.l = key;
      toggle.textContent = label;
      toggle.onclick = () => {
        layers[key] = !layers[key];
        renderLayers();
        syncLayers();
      };
      indicators.append(toggle);
      return [key, toggle];
    });

    function renderLayers() {
      for (const [key, toggle] of layerButtons) {
        toggle.classList.toggle("on", layers[key]);
        toggle.setAttribute("aria-pressed", String(layers[key]));
      }
      const chart = read?.chart;
      vwap.setData(layers.vwap ? chart?.vwap || [] : []);
      candles.setMarkers(layers.structure ? (chart?.events || []).map(event => ({
        time:event.time, position:event.dir === "bull" ? "belowBar" : "aboveBar",
        color:event.dir === "bull" ? "#228454" : "#cd4054", shape:event.dir === "bull" ? "arrowUp" : "arrowDown",
        text:event.type
      })) : []);
      for (const line of priceLines) candles.removePriceLine(line);
      priceLines = [];
      if (!layers.liquidity || !read?.liquidity) return;
      for (const [key, title, color] of [["pdh", "PDH", "#c05621"], ["pdl", "PDL", "#c05621"],
                                         ["or_hi", "Opening range", "#6b7385"], ["or_lo", "", "#6b7385"]]) {
        const level = read.liquidity[key];
        if (level != null) priceLines.push(candles.createPriceLine({price:level, title, color, lineWidth:1, lineStyle:2}));
      }
    }

    function paintZones() {
      const width = container.clientWidth, height = container.clientHeight, ratio = devicePixelRatio || 1;
      if (zones.width !== Math.round(width * ratio) || zones.height !== Math.round(height * ratio)) {
        zones.width = Math.round(width * ratio);
        zones.height = Math.round(height * ratio);
      }
      const ctx = zones.getContext("2d");
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      ctx.clearRect(0, 0, width, height);
      const chart = read?.chart;
      if (chart && (layers.ob || layers.fvg)) {
        const scale = canvas.timeScale();
        const {width:plotWidth, height:plotHeight} = canvas.paneSize();
        ctx.save();
        ctx.beginPath();
        ctx.rect(0, 0, plotWidth, plotHeight);
        ctx.clip();
        const zone = (row, fill, stroke, label) => {
          const left = Math.max(0, scale.timeToCoordinate(row.time) ?? 0);
          const top = candles.priceToCoordinate(row.hi), bottom = candles.priceToCoordinate(row.lo);
          if (top == null || bottom == null || left >= plotWidth) return;
          ctx.fillStyle = fill;
          ctx.fillRect(left, top, plotWidth - left, bottom - top);
          ctx.strokeStyle = stroke;
          ctx.strokeRect(left, top, plotWidth - left, bottom - top);
          ctx.fillStyle = stroke;
          ctx.font = "600 10px monospace";
          ctx.fillText(label, left + 4, top - 3);
        };
        if (layers.ob) for (const row of chart.obs || []) {
          const bull = row.dir > 0;
          zone(row, bull ? "rgba(34,132,84,.14)" : "rgba(205,64,84,.14)", bull ? "#228454" : "#cd4054",
               `Order Block ${row.lo}–${row.hi}`);
        }
        if (layers.fvg) for (const row of chart.fvgs || []) {
          zone(row, "rgba(124,92,230,.14)", "#7c5ce6", `FVG ${row.lo}–${row.hi} · ${row.status}`);
        }
        ctx.restore();
      }
      zoneFrame = requestAnimationFrame(paintZones);
    }

    function controls(result) {
      button.hidden = !eligible(symbol());
      if (active && (button.hidden || !ready(result))) stop();
      if (!active) button.textContent = ready(result) ? "Upstox live · 1m" : "Set up Upstox live";
      pin.pressed = result?.settings.pinned.includes(selected) ?? false;
      pin.setAttribute("aria-pressed", String(pin.pressed));
      pin.textContent = pin.pressed ? "Monitoring in background ✓" : "Monitor Live in background";
      meter.textContent = result ? usage(result) : "";
    }

    function changeLease(sym) {
      // A close and immediate reopen can otherwise reach the server out of order.
      const request = leaseQueue.then(() => api("lease", {client, sym}, sym === null));
      leaseQueue = request.catch(() => {});
      return request;
    }

    async function tick() {
      if (!active || !visible() || busy) return;
      const request = generation, sym = selected;
      busy = true;
      try {
        if (Date.now() >= lastLease + 12000) {
          await changeLease(sym);
          if (request !== generation) return;
          lastLease = Date.now();
        }
        const data = await api("status?" + new URLSearchParams({sym, version:version ?? ""}));
        if (request !== generation) return;
        chartData = data;
        controls(data);
        if (!active) return;
        const q = data.quotes[sym];
        if (data.state === "streaming" && data.selected.includes(sym)) {
          note.textContent = "Upstox connected · " + quoteText(q) + (data.detail ? " · " + data.detail : "");
        } else {
          note.textContent = (data.state === "budget" ? "Upstox paused at the 80% cutoff." : data.detail || "Waiting for Upstox.") +
            (q ? " · Last trade " + quoteText(q) : "");
        }
        if (data.candles) {
          candles.setData(data.candles.map(({volume, ...row}) => row));
          read = data.read;
          renderLayers();
          version = data.version;
          // The first streamed minute can arrive before the session history.
          const first = data.candles[0]?.time;
          const session = time => Math.floor((time + 19800) / 86400);
          if (first != null && (firstCandle == null || first < firstCandle || session(first) !== session(firstCandle))) {
            canvas.timeScale().fitContent();
          }
          firstCandle = first;
        }
      } catch {
        if (request === generation) note.textContent = "Live status unavailable. Retrying…";
      } finally {
        busy = false;
        if (request !== generation && active) tick();
      }
    }

    function stop() {
      if (!active) return;
      generation++;
      active = false;
      selected = null;
      cancelAnimationFrame(zoneFrame);
      panel.hidden = true;
      history.hidden = false;
      oldPrice.hidden = false;
      button.textContent = "Upstox live · 1m";
      button.setAttribute("aria-pressed", "false");
      changeLease(null);
    }

    function start() {
      const sym = symbol();
      if (!eligible(sym) || !visible()) return;
      generation++;
      selected = sym;
      active = true;
      version = null;
      firstCandle = undefined;
      lastLease = 0;
      history.hidden = true;
      oldPrice.hidden = true;
      panel.hidden = false;
      button.textContent = "Back to chart history";
      button.setAttribute("aria-pressed", "true");
      note.textContent = "Waiting for " + sym + " live data…";
      if (!canvas) {
        canvas = LightweightCharts.createChart(container, {autoSize:true,
          layout:{background:{color:"#fff"}, textColor:"#596780"},
          timeScale:{timeVisible:true, secondsVisible:false, tickMarkFormatter:t =>
            new Date(t * 1000).toLocaleTimeString("en-IN", {timeZone:"Asia/Kolkata", hour:"2-digit", minute:"2-digit", hour12:false})},
          localization:{timeFormatter:t => clock.format(t * 1000) + " IST"}});
        candles = canvas.addCandlestickSeries({upColor:"#228454", downColor:"#cd4054", borderVisible:false,
          wickUpColor:"#228454", wickDownColor:"#cd4054"});
        vwap = canvas.addLineSeries({color:"#3b5bdb", lineWidth:1, lineStyle:2,
          priceLineVisible:false, lastValueVisible:false});
      }
      candles.setData([]);
      read = null;
      renderLayers();
      cancelAnimationFrame(zoneFrame);
      zoneFrame = requestAnimationFrame(paintZones);
      controls(status);
      tick();
    }

    button.onclick = () => {
      if (active) stop();
      else if (ready(status)) start();
      else options.openSetup();
    };
    pin.onclick = async () => {
      const sym = selected;
      pin.disabled = true;
      try {
        accept(await api("pin", {sym, pinned:!pin.pressed}));
      } catch (e) {
        if (selected === sym) meter.textContent = e.message;
      } finally { pin.disabled = false; }
    };
    listen(controls);
    addEventListener("pagehide", stop);
    addEventListener("pageshow", tick);
    setInterval(tick, 2000);
    return {
      select() {
        if (active && symbol() !== selected) {
          if (eligible(symbol())) start();
          else stop();
        }
        controls(chartData?.settings.enabled && active ? chartData : status);
      },
      close:stop,
      active:() => active
    };
  }

  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  refresh();
  setInterval(refresh, 5000);
  return {settings, chart};
})();
