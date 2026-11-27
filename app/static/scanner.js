import QrScanner from "./vendor/qr-scanner/qr-scanner.min.js";

const video = document.querySelector("#camera");
const preview = document.querySelector("#camera-preview");
const start = document.querySelector("#scan");
const feedback = document.querySelector("#feedback");
const form = document.querySelector("#result");
let submitted = false;

const scanner = new QrScanner(
  video,
  (result) => {
    if (submitted) return;
    submitted = true;
    scanner.stop();
    form.elements.code.value = result.data;
    form.requestSubmit();
  },
  { returnDetailedScanResult: true, preferredCamera: "environment" },
);

start.addEventListener("click", async () => {
  start.disabled = true;
  feedback.textContent = "Подключаем камеру…";
  preview.hidden = false;
  try {
    await scanner.start();
    feedback.textContent = "Если код не считывается, поместите всю метку в кадр и проверьте освещение.";
  } catch {
    preview.hidden = true;
    start.disabled = false;
    feedback.textContent =
      "Разрешите доступ к камере в настройках браузера. Для просмотра карточки доступен поиск по номеру.";
  }
});

window.addEventListener("pagehide", () => scanner.destroy());
