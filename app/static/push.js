(() => {
  const button = document.getElementById("push-toggle"), status = document.getElementById("push-status");
  if (!button || !status) return;
  const tr = s => window.uiText?.(s) ?? s;
  if (!window.isSecureContext || !("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
    status.textContent = tr("Push не поддерживается этим браузером или подключением."); return;
  }
  let registration, subscription, enabled = false;
  const csrf = document.querySelector('input[name="csrfmiddlewaretoken"]')?.value;
  async function api(action, sub) {
    const r = await fetch(button.dataset.url,{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-CSRFToken":csrf},body:JSON.stringify({action,subscription:sub.toJSON()})});
    if (!r.ok) throw new Error("push");
    return r.json();
  }
  function sync() { button.textContent=tr(enabled?"Отключить":"Включить"); status.textContent=tr(enabled?"Push включены":"Уведомления при закрытом приложении"); button.hidden=false; }
  (async () => {
    try {
      registration = await navigator.serviceWorker.register("/service-worker.js");
      await navigator.serviceWorker.ready;
      subscription = await registration.pushManager.getSubscription();
      if (subscription) enabled = (await api("status",subscription)).enabled;
      sync();
    } catch { status.textContent=tr("Не удалось подключить Push."); }
  })();
  button.addEventListener("click", async () => {
    if (!registration || button.disabled) return;
    button.disabled = true;
    try {
      if (enabled && subscription) {
        await api("disable",subscription); enabled=false;
        await subscription.unsubscribe(); subscription=null;
      } else {
        if (await Notification.requestPermission() !== "granted") { status.textContent=tr("Разрешение на уведомления не получено."); return; }
        const key = button.dataset.key.replace(/-/g,"+").replace(/_/g,"/");
        const bytes = Uint8Array.from(atob(key+"=".repeat((4-key.length%4)%4)),c=>c.charCodeAt(0));
        subscription = await registration.pushManager.getSubscription() || await registration.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:bytes});
        enabled=(await api("enable",subscription)).enabled;
      }
      sync();
    } catch { status.textContent=tr("Не удалось подключить Push."); }
    finally { button.disabled=false; }
  });
})();
