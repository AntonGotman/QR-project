(() => {
  const toggle = document.getElementById("menu-toggle");
  const nav = document.getElementById("app-nav");
  if (!toggle || !nav) return;
  const header = toggle.closest(".app-header");
  const main = document.getElementById("main-content");
  const desktop = window.matchMedia("(min-width: 900px)");

  function setOpen(open, returnFocus = false) {
    open = Boolean(open && !desktop.matches);
    if (!open && !desktop.matches && (returnFocus || nav.contains(document.activeElement))) {
      toggle.focus();
    }
    toggle.setAttribute("aria-expanded", String(open));
    header.classList.toggle("nav-open", open);
    nav.inert = !desktop.matches && !open;
    if (main) main.inert = open;
  }
  function isOpen() { return toggle.getAttribute("aria-expanded") === "true"; }
  toggle.addEventListener("click", () => setOpen(!isOpen()));
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && !desktop.matches && isOpen()) {
      event.preventDefault();
      setOpen(false, true);
    }
  });
  document.addEventListener("click", event => {
    if (!desktop.matches && isOpen() && !nav.contains(event.target) && !toggle.contains(event.target)) {
      setOpen(false);
    }
  });
  nav.addEventListener("click", event => {
    if (!desktop.matches && event.target.closest("a")) setOpen(false);
  });
  const reset = () => setOpen(false);
  if (desktop.addEventListener) desktop.addEventListener("change", reset);
  else desktop.addListener(reset);
  window.addEventListener("pageshow", event => {
    if (event.persisted) reset();
  });
  reset();
  document.body.classList.add("nav-ready");
})();
