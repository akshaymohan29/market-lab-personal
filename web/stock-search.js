"use strict";
for (const form of document.querySelectorAll(".stock-search")) {
  const input = form.querySelector("input");
  const popup = form.querySelector(".stock-search-popup");
  const status = form.querySelector(".stock-search-status");
  const list = form.querySelector('[role="listbox"]');
  const newTab = form.hasAttribute("data-new-tab");
  let timer, lookup, active = -1;

  function show(message, stocks = []) {
    active = -1;
    input.removeAttribute("aria-activedescendant");
    status.textContent = message;
    list.replaceChildren(...stocks.map(({sym, name}, index) => {
      const option = document.createElement("a");
      option.id = `${list.id}-${index}`;
      option.setAttribute("role", "option");
      option.setAttribute("aria-selected", "false");
      option.tabIndex = -1;
      option.dataset.symbol = sym;
      option.href = "/?" + new URLSearchParams({chart: sym, tf: "1d"});
      if (newTab) {
        option.target = "_blank";
        option.rel = "noopener";
      }
      const ticker = document.createElement("strong");
      ticker.textContent = sym;
      option.append(ticker);
      if (name && name !== sym) {
        const company = document.createElement("small");
        company.textContent = name;
        option.append(company);
      }
      return option;
    }));
    input.setAttribute("aria-expanded", String(stocks.length > 0));
    list.hidden = stocks.length === 0;
    popup.hidden = !message && !stocks.length;
  }

  function close() {
    clearTimeout(timer);
    lookup?.controller.abort();
    lookup = null;
    show("");
  }

  function findStocks() {
    clearTimeout(timer);
    if (lookup) return lookup.done;
    const query = input.value.trim();
    if (!query) return;
    const controller = new AbortController();
    const params = new URLSearchParams({q: query, type: "stock"});
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]);
    show("Searching…");
    const done = fetch("/api/search?" + params, {signal})
      .then(response => {
        if (!response.ok) throw Error("Stock search failed.");
        return response.json();
      })
      .then(results => {
        if (controller.signal.aborted) return;
        const ticker = query.toUpperCase();
        const stocks = results.filter(result => result.type === "stock");
        // Older running servers return catalogue order and mixed results.
        stocks.sort((a, b) => Number(b.sym === ticker) - Number(a.sym === ticker));
        show(stocks.length ? "" : "No matching stocks. Try another name or ticker.", stocks);
      })
      .catch(() => {
        if (controller.signal.aborted) return;
        lookup = null;
        show("Stock search is unavailable. Try again.");
      });
    lookup = {controller, done};
    return done;
  }

  function highlight(index) {
    list.children[active]?.setAttribute("aria-selected", "false");
    active = index;
    const option = list.children[active];
    option.setAttribute("aria-selected", "true");
    input.setAttribute("aria-activedescendant", option.id);
    option.scrollIntoView({block: "nearest"});
  }

  input.addEventListener("input", () => {
    close();
    if (input.value.trim()) timer = setTimeout(findStocks, 160);
  });
  input.addEventListener("focus", () => {
    if (input.value.trim()) findStocks();
  });
  input.addEventListener("keydown", event => {
    if (event.key === "Escape" && (!popup.hidden || input.value)) {
      event.preventDefault();
      event.stopPropagation();
      input.value = "";
      close();
      return;
    }
    const options = list.children;
    if (!options.length || !["ArrowDown", "ArrowUp"].includes(event.key)) return;
    event.preventDefault();
    const step = event.key === "ArrowDown" ? 1 : -1;
    if (active < 0) highlight(step > 0 ? 0 : options.length - 1);
    else highlight((active + step + options.length) % options.length);
  });
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const pending = findStocks();
    await pending;
    if (!pending || pending !== lookup?.done || !list.children.length) return;
    const first = list.firstElementChild;
    if (active >= 0) list.children[active].click();
    else if (list.children.length === 1 || first.dataset.symbol === input.value.trim().toUpperCase()) first.click();
    else highlight(0);
  });
  form.addEventListener("focusout", event => {
    if (!form.contains(event.relatedTarget)) close();
  });
  document.addEventListener("pointerdown", event => {
    if (!form.contains(event.target)) close();
  });
  list.addEventListener("click", event => {
    const option = event.target.closest('[role="option"]');
    if (!option) return;
    if (!newTab && window.showUpdatedChart && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
      event.preventDefault();
      window.showUpdatedChart(option.dataset.symbol, "1d");
    }
    input.value = "";
    setTimeout(close, 0);
  });
}
