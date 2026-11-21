const lease = document.querySelector("#lease");
const live = lease.dataset.live === "true";
let finished = false;
let disconnected = false;
async function signal(url) {
  const response = await fetch(url, {method:"POST", body:new FormData(lease)});
  if (response.redirected || response.status === 403) {
    location.replace(lease.dataset.detail);
    return;
  }
  if (!response.ok) return;
  if ((await response.json()).state !== "waiting") {
    finished = true;
    location.replace(lease.dataset.detail);
  }
}
function poll() {
  const endpoint = disconnected ? lease.dataset.cancel : lease.dataset.beat;
  return signal(live ? endpoint : lease.dataset.status).catch(() => {});
}
const timer = setInterval(poll, 5000);
if (live) {
  document.querySelector("#cancel").onclick = () => signal(lease.dataset.cancel);
  window.addEventListener("offline", () => {
    disconnected = true;
    navigator.sendBeacon(lease.dataset.cancel,new FormData(lease));
  });
  window.addEventListener("online", poll);
}
window.addEventListener("pagehide", () => {
  clearInterval(timer);
  if (live && !finished) navigator.sendBeacon(lease.dataset.cancel,new FormData(lease));
});
