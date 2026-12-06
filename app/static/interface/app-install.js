"use strict";

const appRegistration = "serviceWorker" in navigator
  ? navigator.serviceWorker.register("/sw.js").catch(() => null)
  : Promise.resolve(null);

let installPrompt = null;
let appInstalled = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;

function refreshInstallControls() {
  const trigger = document.querySelector('[data-action="install-app"]');
  if (!trigger) return;
  trigger.hidden = appInstalled;
  trigger.textContent = installPrompt ? "Установить QRTrail" : "Как установить";
  if (appInstalled) {
    document.getElementById("install-status").textContent = "Приложение установлено.";
    document.getElementById("install-external").hidden = true;
  }
}

window.addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault();
  installPrompt = event;
  const status = document.getElementById("install-status");
  if (status && !appInstalled) {
    status.textContent = "";
    document.getElementById("install-external").hidden = true;
  }
  refreshInstallControls();
});
window.addEventListener("appinstalled", () => {
  installPrompt = null;
  appInstalled = true;
  refreshInstallControls();
});

function showInstallFallback(status) {
  if (!status.isConnected) return;
  if (window.top !== window.self) {
    status.textContent = "Откройте QRTrail в отдельной вкладке браузера и нажмите «Установить QRTrail» ещё раз.";
    document.getElementById("install-external").hidden = false;
  } else {
    status.textContent = "На iPhone в Safari: «Поделиться» → «На экран Домой». На Android и ПК: «Установить приложение» или «Добавить на главный экран» в меню браузера.";
  }
}

async function installQRTrail() {
  const trigger = document.querySelector('[data-action="install-app"]');
  const status = document.getElementById("install-status");
  if (!installPrompt) {
    showInstallFallback(status);
    return;
  }
  const prompt = installPrompt;
  installPrompt = null;
  trigger.disabled = true;
  status.textContent = "";
  try {
    await prompt.prompt();
    const { outcome } = await prompt.userChoice;
    if (outcome === "dismissed") showInstallFallback(status);
  } catch {
    showInstallFallback(status);
  } finally {
    trigger.disabled = false;
    refreshInstallControls();
  }
}

async function testQRTrailNotification() {
  const status = document.getElementById("notification-status");
  if (!("Notification" in window) || !("serviceWorker" in navigator)) {
    status.textContent = "Системные уведомления недоступны. На iPhone сначала добавьте приложение на экран «Домой».";
    return;
  }
  try {
    const permission = Notification.permission === "default" ? await Notification.requestPermission() : Notification.permission;
    if (permission !== "granted") {
      status.textContent = "Уведомления не разрешены. Доступ можно изменить в настройках сайта в браузере.";
      return;
    }
    const registration = await appRegistration;
    if (!registration) throw new Error("Service worker unavailable");
    const ready = registration.active ? registration : await navigator.serviceWorker.ready;
    await ready.showNotification("QRTrail", {
      body: "Тестовое уведомление. Системные уведомления работают.",
      icon: "/static/interface/icons/icon-192.png",
      tag: "qrtrail-notification-test"
    });
    status.textContent = "Тестовое уведомление отправлено.";
  } catch {
    status.textContent = "Не удалось показать уведомление в этом браузере.";
  }
}

refreshInstallControls();
document.querySelector('[data-action="install-app"]')?.addEventListener("click", installQRTrail);
document.querySelector("#test-notification")?.addEventListener("click", testQRTrailNotification);
