// One density preference for the dashboard, its shadow roots and standalone pages.
(() => {
  const root = document.documentElement;
  const key = "ml-density";
  let control;
  function apply(value) {
    const compact = value !== "comfortable";
    root.dataset.density = compact ? "compact" : "comfortable";
    if (control) {
      control.setAttribute("aria-pressed", String(compact));
      control.title = compact ? "Use more spacing" : "Use compact spacing";
    }
  }
  function read() {
    try { return localStorage.getItem(key); } catch { return null; }
  }
  apply(read());
  addEventListener("storage", e => {
    if (e.key === key || e.key === null) apply(read());
  });
  document.addEventListener("DOMContentLoaded", () => {
    const slot = document.querySelector("[data-layout-controls]");
    if (!slot) return;
    control = document.createElement("button");
    control.id = "compact-toggle";
    control.type = "button";
    control.innerHTML = '<svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true"><path d="M2 3h12M2 8h12M2 13h12"/></svg>Compact';
    apply(root.dataset.density);
    control.onclick = () => {
      apply(root.dataset.density === "compact" ? "comfortable" : "compact");
      try { localStorage.setItem(key, root.dataset.density); } catch {}
    };
    slot.append(control);
  });
})();
