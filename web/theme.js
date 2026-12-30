// Use the dashboard preference on every page before the first paint.
(() => {
  if (window.marketLabTheme) return;
  const root = document.documentElement, key = "ml-theme";
  let control;
  const moon = '<path d="M20.9 13a8.5 8.5 0 0 1-9.9-9.9A8.5 8.5 0 1 0 20.9 13Z"/>';
  const sun = '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M4.9 4.9l1.4 1.4m11.4 11.4 1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>';
  function read() {
    try { return localStorage.getItem(key) === "dark" ? "dark" : "light"; }
    catch { return "light"; }
  }
  function draw() {
    if (!control) return;
    const dark = root.classList.contains("dark");
    const label = dark ? "Switch to light mode" : "Switch to dark mode";
    control.setAttribute("aria-label", label);
    control.setAttribute("aria-pressed", String(dark));
    control.title = label;
    control.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      (dark ? sun : moon) + "</svg>";
  }
  function apply(mode, save = false) {
    const theme = mode === "dark" ? "dark" : "light";
    root.classList.toggle("dark", theme === "dark");
    root.dataset.theme = theme;
    if (save) { try { localStorage.setItem(key, theme); } catch {} }
    draw();
    document.dispatchEvent(new CustomEvent("marketlab:theme-change", {detail:{theme}}));
  }
  function toggle() { apply(root.classList.contains("dark") ? "light" : "dark", true); }
  apply(read());
  window.marketLabTheme = Object.freeze({set:mode => apply(mode, true), toggle});
  addEventListener("storage", event => {
    if (event.key === key || event.key === null) apply(read());
  });
  document.addEventListener("DOMContentLoaded", () => {
    control = document.getElementById("theme");
    const slot = document.querySelector("[data-layout-controls]");
    if (!control && slot) {
      control = document.createElement("button");
      control.id = "theme";
      slot.append(control);
    }
    if (!control) return;
    control.type = "button";
    control.classList.add("ml-theme-toggle");
    control.addEventListener("click", toggle);
    draw();
  });
})();
