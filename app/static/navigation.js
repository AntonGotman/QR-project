(() => {
  const toggle = document.getElementById("menu-toggle");
  const nav = document.getElementById("app-nav");
  const main = document.getElementById("main-content");
  if (!toggle || !nav || !main) return;
  const header = toggle.closest(".app-header");
  const backdrop = header.querySelector(".nav-backdrop");
  const desktop = window.matchMedia("(min-width: 900px)");
  const root = document.documentElement;
  const body = document.body;
  let open = false;

  function measureHeader() {
    if (!desktop.matches) body.style.setProperty("--header-height", header.offsetHeight + "px");
  }
  function setOpen(next, returnFocus = false) {
    next = Boolean(next && !desktop.matches);
    if (next && !open) {
      // Blur an editable control before opening the drawer, not the page itself.
      if (main.contains(document.activeElement)) toggle.focus({preventScroll:true});
      nav.scrollTop = 0;
    }
    if (!next && !desktop.matches && (returnFocus || nav.contains(document.activeElement))) {
      toggle.focus({preventScroll:true});
    }
    open = next;
    toggle.setAttribute("aria-expanded", String(open));
    header.classList.toggle("nav-open", open);
    body.classList.toggle("drawer-open", open);
    nav.inert = !desktop.matches && !open;
    main.inert = open;
  }
  toggle.addEventListener("click", () => setOpen(!open));
  backdrop?.addEventListener("click", () => setOpen(false, true));
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && open && !event.defaultPrevented) {
      event.preventDefault();
      setOpen(false, true);
    }
  });
  nav.addEventListener("click", event => {
    if (open && event.target.closest("a")) setOpen(false);
  });

  // Preserve the per-history-entry position when navigating back. No global
  // window scroll restoration is performed on opening or closing the drawer.
  const historyKey = "qrMainScroll";
  function savePosition() {
    if (desktop.matches) return;
    try { history.replaceState({...history.state, [historyKey]:main.scrollTop}, ""); } catch {}
  }
  function restorePosition() {
    if (desktop.matches) return;
    const value = history.state?.[historyKey];
    if (Number.isFinite(value)) main.scrollTop = Math.max(0,value);
  }
  function onBreakpoint() {
    setOpen(false);
    root.classList.toggle("mobile-shell-ready", !desktop.matches);
    measureHeader();
  }
  body.classList.add("nav-ready");
  onBreakpoint();
  if (desktop.addEventListener) desktop.addEventListener("change", onBreakpoint);
  else desktop.addListener(onBreakpoint);
  if (window.ResizeObserver) new ResizeObserver(measureHeader).observe(header);
  else window.addEventListener("resize", measureHeader);
  window.addEventListener("pagehide", () => { savePosition(); setOpen(false); });
  window.addEventListener("pageshow", () => { setOpen(false); measureHeader(); restorePosition(); });
  restorePosition();
})();
