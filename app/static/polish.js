(() => {
  const body = document.body, main = document.getElementById("main-content");
  const account = body.dataset.account;
  const page = main?.dataset.page;
  const get = key => { try { return sessionStorage.getItem(key); } catch { return null; } };
  const put = (key,value) => { try { sessionStorage.setItem(key,value); } catch {} };
  const del = key => { try { sessionStorage.removeItem(key); } catch {} };
  // Password visibility never changes the submitted field name or value.
  for (const input of document.querySelectorAll('input[type="password"]')) {
    const wrap = document.createElement("span"); wrap.className = "password-wrap";
    input.before(wrap); wrap.append(input);
    const button = document.createElement("button"); button.type = "button"; button.className = "password-toggle";
    const eye = '<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>';
    function sync() { const shown = input.type === "text"; button.setAttribute("aria-label", shown ? (window.uiText?.("Скрыть пароль") ?? "Скрыть пароль") : (window.uiText?.("Показать пароль") ?? "Показать пароль")); button.setAttribute("aria-pressed", String(shown)); button.innerHTML = eye + (shown ? '<path d="m3 3 18 18"/>' : '') + '</svg>'; }
    sync(); wrap.append(button);
    document.addEventListener("ui-language-change", sync);
    button.addEventListener("click", () => { input.type = input.type === "password" ? "text" : "password"; sync(); });
  }
  // Preserve native submitter name/value. Disable only after serialization is scheduled.
  const busy = new Map();
  document.addEventListener("submit", event => {
    const form = event.target;
    if (event.defaultPrevented || form.method.toLowerCase() !== "post" || ["movement","result","lease","link-check"].includes(form.id)) return;
    if (busy.has(form)) { event.preventDefault(); return; }
    const submitter = event.submitter || form.querySelector('button:not([type]),button[type="submit"],input[type="submit"]');
    const record = {submitter};
    busy.set(form, record);
    if (submitter) { submitter.classList.add("is-loading"); submitter.setAttribute("aria-busy", "true"); }
    form.classList.add("form-submitting");
  });
  window.addEventListener("pageshow", () => {
    for (const [form,record] of busy) {
      form.classList.remove("form-submitting");
      record.submitter?.classList.remove("is-loading");
      record.submitter?.removeAttribute("aria-busy");
      busy.delete(form);
    }
  });
  // A full-size viewer, using only the already authorized photo URL.
  for (const trigger of document.querySelectorAll(".photo-open")) {
    const source = trigger.querySelector("img");
    if (!source || !window.HTMLDialogElement?.prototype.showModal) continue;
    trigger.addEventListener("click", () => {
      const dialog = document.createElement("dialog"); dialog.className = "photo-viewer";
      dialog.setAttribute("aria-label", source.alt || (window.uiText?.("Фотография предмета") ?? "Фотография предмета"));
      const bar = document.createElement("div"); bar.className = "photo-viewer-bar";
      const stage = document.createElement("div"); stage.className = "photo-viewer-stage";
      const photo = document.createElement("img"); photo.src = source.currentSrc || source.src; photo.alt = source.alt;
      stage.append(photo);
      let zoom = 1;
      const button = (label, text, handler) => { const b = document.createElement("button"); b.type = "button"; b.setAttribute("aria-label",label); b.textContent=text; b.onclick=handler; bar.append(b); return b; };
      function resize() { photo.style.width = (zoom * 100) + "%"; photo.style.maxHeight = zoom === 1 ? "100%" : "none"; }
      button((window.uiText?.("Уменьшить") ?? "Уменьшить"), "−", () => { zoom=Math.max(1,zoom-.5); resize(); });
      button((window.uiText?.("Увеличить") ?? "Увеличить"), "+", () => { zoom=Math.min(4,zoom+.5); resize(); });
      button((window.uiText?.("Закрыть фото") ?? "Закрыть фото"), "×", () => dialog.close());
      dialog.append(bar,stage); body.append(dialog);
      dialog.addEventListener("close", () => { dialog.remove(); trigger.focus({preventScroll:true}); }, {once:true});
      dialog.showModal(); resize();
    });
  }
  // Per-account, per-tab history; store IDs only, never names, photos or signed tickets.
  if (account) {
    const catalogKey = "qr-catalog-" + account, recentKey = "qr-recent-" + account;
    const catalogPath = "/workspace/";
    function saveCatalog() { if (page === "workspace") put(catalogKey, location.pathname + location.search); }
    saveCatalog();
    window.addEventListener("catalog-location-change", saveCatalog);
    for (const link of document.querySelectorAll("[data-catalog-link]")) {
      const saved = get(catalogKey);
      if (saved && saved.startsWith(catalogPath + "?") && page !== "workspace") link.href = saved;
    }
    document.querySelector("#catalog-form a[href='/workspace/']")?.addEventListener("click", () => del(catalogKey));
    let recent = [];
    try { recent = JSON.parse(get(recentKey) || "[]").filter(id => /^\d+$/.test(id)).slice(0,8); } catch {}
    const current = main?.querySelector("[data-recent-item]")?.dataset.recentItem;
    if (current && /^\d+$/.test(current)) {
      recent = [current,...recent.filter(id=>id!==current)].slice(0,8);
      put(recentKey,JSON.stringify(recent));
    }
    const panel = document.getElementById("recent-items");
    if (panel && recent.length) {
      // Fetch current names only from the permission-protected endpoint.
      const target = new URL(panel.dataset.url, location.href);
      target.searchParams.set("ids", recent.join(","));
      fetch(target, {cache:"no-store"}).then(r => r.ok ? r.json() : []).then(records => {
        if (!Array.isArray(records) || !records.length) return;
        const list = document.getElementById("recent-list");
        for (const item of records) {
          const link = document.createElement("a"); link.className="row"; link.href=item.url; link.textContent=item.label; list.append(link);
        }
        panel.hidden=false;
      }).catch(()=>{});
      document.getElementById("recent-clear")?.addEventListener("click",()=>{del(recentKey);panel.hidden=true;});
    }
    for (const form of document.querySelectorAll(".profile-session form")) form.addEventListener("submit",()=>{del(catalogKey);del(recentKey);});
  }
  let installPrompt = null;
  const install = document.getElementById("install-app");
  window.addEventListener("beforeinstallprompt", event => { event.preventDefault(); installPrompt=event; if(install) install.hidden=false; });
  install?.addEventListener("click", async () => { if(!installPrompt) return; try { await installPrompt.prompt(); } finally { installPrompt=null; install.hidden=true; } });
  window.addEventListener("appinstalled",()=>{if(install)install.hidden=true;});
  if (window.isSecureContext && "serviceWorker" in navigator) navigator.serviceWorker.register("/service-worker.js").catch(()=>{});
})();
