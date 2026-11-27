(() => {
  const toggle = document.getElementById("menu-toggle");
  const nav = document.getElementById("app-nav");
  if (!toggle || !nav) return;
  const header = toggle.closest(".app-header");
  const main = document.getElementById("main-content");
  const bottom = document.getElementById("bottom-nav");
  const desktop = window.matchMedia("(min-width: 900px)");
  const root = document.documentElement;
  const body = document.body;
  let scrollPosition = null;
  let lastTouchY = null;

  function lockPage() {
    if (scrollPosition) return;
    scrollPosition = { x: window.scrollX, y: window.scrollY };
    body.style.setProperty("--drawer-scroll-top", -scrollPosition.y + "px");
    body.style.setProperty("--drawer-header-height", header.getBoundingClientRect().height + "px");
    body.classList.add("nav-scroll-locked");
    root.classList.add("nav-scroll-locked");
  }
  function unlockPage() {
    if (!scrollPosition) return;
    const { x, y } = scrollPosition;
    scrollPosition = null;
    root.classList.remove("nav-scroll-locked");
    body.classList.remove("nav-scroll-locked");
    body.style.removeProperty("--drawer-scroll-top");
    body.style.removeProperty("--drawer-header-height");
    window.scrollTo({ left: x, top: y, behavior: "instant" });
  }
  function setOpen(open, returnFocus = false) {
    open = Boolean(open && !desktop.matches);
    if (open && !isOpen()) {
      lockPage();
      nav.scrollTop = 0;
    }
    if (!open && !desktop.matches && (returnFocus || nav.contains(document.activeElement))) {
      toggle.focus({ preventScroll: true });
    }
    toggle.setAttribute("aria-expanded", String(open));
    header.classList.toggle("nav-open", open);
    nav.inert = !desktop.matches && !open;
    if (main) main.inert = open;
    if (bottom) bottom.inert = open;
    if (!open) unlockPage();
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
  // Prevent scroll chaining even in mobile browsers that ignore overscroll-behavior.
  document.addEventListener("touchstart", event => {
    lastTouchY = event.touches.length === 1 ? event.touches[0].clientY : null;
  }, { passive: true });
  document.addEventListener("touchmove", event => {
    if (!isOpen() || desktop.matches || event.touches.length !== 1) return;
    const y = event.touches[0].clientY;
    const delta = lastTouchY === null ? 0 : y - lastTouchY;
    lastTouchY = y;
    const atTop = nav.scrollTop <= 0;
    const atBottom = nav.scrollTop + nav.clientHeight >= nav.scrollHeight - 1;
    if (!nav.contains(event.target) || nav.scrollHeight <= nav.clientHeight ||
        (atTop && delta > 0) || (atBottom && delta < 0)) {
      if (event.cancelable) event.preventDefault();
    }
  }, { passive: false });
  const reset = () => setOpen(false);
  if (desktop.addEventListener) desktop.addEventListener("change", reset);
  else desktop.addListener(reset);
  window.addEventListener("pagehide", reset);
  window.addEventListener("pageshow", event => {
    if (event.persisted) reset();
  });
  reset();
  body.classList.add("nav-ready");
})();
