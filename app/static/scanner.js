import QrScanner from "./vendor/qr-scanner/qr-scanner.min.js";

const video = document.querySelector("#camera");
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
  video.hidden = false;
  try {
    await scanner.start();
  } catch {
    video.hidden = true;
    start.disabled = false;
    feedback.textContent =
      "Проверьте разрешение камеры или выберите сотрудника из списка.";
  }
});

window.addEventListener("pagehide", () => scanner.destroy());
