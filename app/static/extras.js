(() => {
  const tr = s => window.uiText?.(s) ?? s;
  const connection = document.getElementById("connection-state");
  if (connection) {
    let checking = false;
    async function check() {
      if (checking || document.hidden) return;
      if (navigator.onLine === false) { connection.hidden = false; return; }
      checking = true;
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 5000);
      try {
        const response = await fetch(connection.dataset.url, {cache:"no-store",credentials:"same-origin",signal:controller.signal});
        connection.hidden = response.status === 204;
      } catch { connection.hidden = false; }
      finally { clearTimeout(timer); checking=false; }
    }
    window.addEventListener("offline", () => connection.hidden = false);
    window.addEventListener("online", check);
    document.addEventListener("visibilitychange", check);
    check(); setInterval(check, 15000);
  }
  const profileCopyTimers = new Map();
  function profileCopyFeedback(button, status, success) {
    if (!status) return;
    if (!status.dataset.initialText) status.dataset.initialText = status.textContent;
    const previous = profileCopyTimers.get(status);
    if (previous) { clearTimeout(previous.timer); previous.button.removeAttribute("data-copied"); }
    if (success) button.dataset.copied = "true";
    status.dataset.copyFeedback = success ? "success" : "error";
    status.textContent = tr(success ? "Скопировано" : "Не удалось скопировать");
    const timer = setTimeout(() => {
      button.removeAttribute("data-copied");
      status.removeAttribute("data-copy-feedback");
      status.textContent = status.dataset.initialText;
      profileCopyTimers.delete(status);
    }, 2200);
    profileCopyTimers.set(status, {timer, button});
  }
  for (const button of document.querySelectorAll("[data-copy]")) {
    button.addEventListener("click", async () => {
      const profileStatus = button.dataset.copyStatus;
      const status = profileStatus ? document.getElementById(profileStatus) : button.parentElement.querySelector(".copy-status");
      try {
        if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(button.dataset.copy);
        else {
          const field = document.createElement("textarea"); field.value = button.dataset.copy;
          field.style.position="fixed"; field.style.opacity="0"; document.body.append(field);
          field.select(); const ok = document.execCommand("copy"); field.remove(); button.focus();
          if (!ok) throw new Error("copy");
        }
        if (profileStatus) profileCopyFeedback(button, status, true);
        else if (status) status.textContent = tr("ID скопирован");
      } catch {
        if (profileStatus) profileCopyFeedback(button, status, false);
        else if (status) status.textContent = tr("Не удалось скопировать ID");
      }
    });
  }
  const all = document.getElementById("transfer-all");
  if (all) {
    const boxes = [...document.querySelectorAll('input[name="items"]')];
    function sync() { const count = boxes.filter(b=>b.checked).length; all.checked = count === boxes.length; all.indeterminate = count > 0 && !all.checked; const counter = document.getElementById("transfer-count"); if (counter) counter.textContent = String(count); }
    all.closest("label").hidden=false;
    const countRow = document.getElementById("transfer-count-row"); if (countRow) countRow.hidden=false;
    all.addEventListener("change",()=>{ boxes.forEach(b=>b.checked=all.checked); sync(); });
    boxes.forEach(b=>b.addEventListener("change",sync)); sync();
  }
  const account = document.body.dataset.account;
  if (!account) return;
  const key = "qr-favorites-" + account;
  let ids = [];
  try { ids = JSON.parse(localStorage.getItem(key)||"[]").filter(s=>/^(item|place):\d+$/.test(s)).slice(0,50); } catch {}
  const save = () => { try { localStorage.setItem(key,JSON.stringify(ids)); } catch {} };
  for (const button of document.querySelectorAll("[data-favorite]")) {
    function sync() { const active=ids.includes(button.dataset.favorite); button.setAttribute("aria-pressed",String(active)); button.title=tr(active?"Удалить из избранного":"Добавить в избранное"); button.setAttribute("aria-label",button.title); }
    button.addEventListener("click",()=>{ const id=button.dataset.favorite; ids=ids.includes(id)?ids.filter(v=>v!==id):[id,...ids].slice(0,50); save(); sync(); }); sync();
  }
  const panel = document.getElementById("favorite-items");
  if (panel && ids.length) {
    const url = new URL(panel.dataset.url,location.href); url.searchParams.set("ids",ids.join(","));
    fetch(url,{cache:"no-store"}).then(r=>r.ok?r.json():null).then(records=>{
      if (!Array.isArray(records)) return;
      ids=ids.filter(id=>records.some(r=>r.key===id));save();
      const list=document.getElementById("favorite-list");
      for (const id of ids) {
        const record=records.find(r=>r.key===id);
        const row=document.createElement("div");row.className="favorite-row";
        const link=document.createElement("a");link.href=record.url;link.textContent=record.label;
        const remove=document.createElement("button");remove.type="button";remove.className="secondary icon-tool";remove.textContent="×";remove.setAttribute("aria-label",tr("Удалить из избранного"));
        remove.onclick=()=>{ids=ids.filter(v=>v!==id);save();row.remove();panel.hidden=!ids.length;};
        row.append(link,remove);list.append(row);
      }
      panel.hidden=!ids.length;
    }).catch(()=>{});
  }
})();
