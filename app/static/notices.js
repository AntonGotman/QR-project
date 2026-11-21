const inbox = document.querySelector("#inbox");
async function refresh() {
  try {
    const response = await fetch(inbox.dataset.state, {cache:"no-store"});
    if (!response.ok) return;
    const state = await response.json();
    if (state.status !== inbox.dataset.status || state.limited !== (inbox.dataset.limited === "true")) {
      location.replace(inbox.dataset.profile);
      return;
    }
    inbox.textContent = state.unread ? "Уведомления (" + state.unread + ")" : "Уведомления";
  } catch { /* The next poll refreshes the counter. */ }
}
refresh();
const timer = setInterval(refresh,10000);
window.addEventListener("pagehide",()=>clearInterval(timer));
