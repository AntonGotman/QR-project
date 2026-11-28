const inbox = document.querySelector("#inbox");
const popup = document.querySelector("#notice-popup");
const storageKey = "notice-last-" + inbox.dataset.user;
let last = 0;
let pending = false;

function show(notice) {
  const card = document.createElement("article");
  const title = document.createElement("strong");
  title.textContent = window.uiText?.(notice.title) ?? notice.title;
  const text = document.createElement("p");
  text.textContent = notice.text;
  const open = document.createElement("a");
  open.href = inbox.href;
  open.textContent = (window.uiText?.("Открыть уведомления") ?? "Открыть уведомления");
  const close = document.createElement("button");
  close.type = "button";
  close.className = "secondary";
  close.textContent = (window.uiText?.("Закрыть") ?? "Закрыть");
  close.onclick = () => card.remove();
  if (document.querySelector('main[data-page="workspace"],main[data-page="search"]')) {
    card.append(title, text, open, close);
  } else {
    const actions = document.createElement("div");
    actions.className = "notice-popup-actions";
    actions.append(open, close);
    card.append(title, text, actions);
  }
  popup.append(card);
}

async function refresh() {
  if (pending) return;
  pending = true;
  try {
    try { last = Math.max(last, Number(localStorage.getItem(storageKey)) || 0); } catch {}
    const url = new URL(inbox.dataset.state, location.href);
    url.searchParams.set("after", last);
    const response = await fetch(url, {cache: "no-store"});
    if (!response.ok) return;
    const state = await response.json();
    if (state.status !== inbox.dataset.status || state.limited !== (inbox.dataset.limited === "true")) {
      location.replace(inbox.dataset.profile);
      return;
    }
    for (const id of ["menu-unread", "inbox-unread"]) {
      const badge = document.getElementById(id);
      if (!badge) continue;
      badge.hidden = !state.unread;
      badge.textContent = state.unread > 99 ? "99+" : String(state.unread);
      badge.setAttribute("aria-label", (window.uiText?.("Непрочитанных: ") ?? "Непрочитанных: ") + state.unread);
    }
    for (const notice of state.notices) {
      show(notice);
      last = notice.id;
      try { localStorage.setItem(storageKey, String(last)); } catch {}
    }
  } catch { /* Retry on the next poll. */ }
  finally { pending = false; }
}
refresh();
setInterval(refresh, 10000);
