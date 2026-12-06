import { setupCamera } from "./camera.js";
import { readQrCodes } from "./qr-decoder.js";

const startCamera = document.querySelector("#start-camera");
const chooseFile = document.querySelector("#choose-file");
const chooseCameraFile = document.querySelector("#choose-camera-file");
const photoFile = document.querySelector("#photo-file");
const serverPhoto = document.querySelector("#server-photo");
const feedback = document.querySelector("#feedback");
const form = document.querySelector("#scan-form");

const maxPhotoBytes = 16 * 1024 * 1024;
const maxPhotoPixels = 50_000_000;
const closeCamera = setupCamera(startCamera, submitCode, message => {
    feedback.textContent = message;
});

function setBusy(busy) {
    startCamera.disabled = busy;
    chooseFile.disabled = busy;
    chooseCameraFile.disabled = busy;
    serverPhoto.disabled = busy;
}

const entry = document.querySelector("#scanner-entry");
function openScanner() {
    if (entry && !entry.open) entry.showModal();
    document.querySelector("#scanner-hint").hidden = localStorage.getItem("qrtrail-scan-hints") === "0";
}
openScanner();
if (entry && document.referrer) {
    const previous = new URL(document.referrer);
    if (previous.origin === location.origin && previous.pathname !== location.pathname && previous.pathname !== "/login/") {
        entry.querySelector(".camera-close").href = previous.href;
    }
}
entry?.addEventListener("cancel", event => {
    event.preventDefault();
    entry.querySelector(".camera-close").click();
});

let scanAudio;

for (const button of [startCamera, chooseFile, chooseCameraFile]) {
    button.addEventListener("click", () => {
        if (localStorage.getItem("qrtrail-scan-sound") !== "1" || !window.AudioContext) return;
        try {
            scanAudio ??= new AudioContext();
            scanAudio.resume().catch(() => {});
        } catch { /* Reading a label also works without audio. */ }
    });
}

function signalRead() {
    if (localStorage.getItem("qrtrail-scan-vibration") === "1") navigator.vibrate?.(60);
    if (localStorage.getItem("qrtrail-scan-sound") !== "1" || scanAudio?.state !== "running") return;
    const tone = scanAudio.createOscillator();
    const gain = scanAudio.createGain();
    const now = scanAudio.currentTime;
    gain.gain.setValueAtTime(0.07, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.12);
    tone.frequency.value = 760;
    tone.connect(gain).connect(scanAudio.destination);
    tone.start(now);
    tone.stop(now + 0.12);
}

function submitCode(code) {
    signalRead();
    closeCamera();
    photoFile.value = "";
    feedback.textContent = "QR-код прочитан. Проверяем метку…";
    form.elements.code.value = code;
    form.requestSubmit();
}

function openFilePicker() {
    closeCamera();
    photoFile.value = "";
    serverPhoto.hidden = true;
    feedback.textContent = "";
    photoFile.click();
}

chooseFile.addEventListener("click", openFilePicker);
chooseCameraFile.addEventListener("click", openFilePicker);

async function readPhoto(file) {
    const url = URL.createObjectURL(file);
    try {
        const image = new Image();
        image.src = url;
        await image.decode();
        const width = image.naturalWidth;
        const height = image.naturalHeight;
        if (width * height > maxPhotoPixels) {
            return null;
        }
        const scale = Math.min(1, 3200 / Math.max(width, height));
        const canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.round(width * scale));
        canvas.height = Math.max(1, Math.round(height * scale));
        const context = canvas.getContext("2d", { alpha: false });
        context.fillStyle = "white";
        context.fillRect(0, 0, canvas.width, canvas.height);
        context.drawImage(image, 0, 0, canvas.width, canvas.height);
        return await readQrCodes(context.getImageData(0, 0, canvas.width, canvas.height));
    } finally {
        URL.revokeObjectURL(url);
    }
}

photoFile.addEventListener("change", async () => {
    const file = photoFile.files[0];
    if (!file) return;
    if (file.size > maxPhotoBytes) {
        feedback.textContent = "Файл больше 16 МБ. Обрежьте снимок вокруг метки и выберите его снова.";
        return;
    }
    feedback.textContent = "Читаем QR-код на снимке…";
    setBusy(true);
    try {
        const codes = await readPhoto(file);
        if (!codes) {
            feedback.textContent = "Разрешение больше 50 Мп. Обрежьте снимок вокруг метки.";
            setBusy(false);
            return;
        }
        if (codes.length === 0) throw new Error("QR-код не найден.");
        if (codes.length > 1) {
            feedback.textContent = "На фото несколько QR-кодов. Обрежьте фото или снимите метку заново.";
            serverPhoto.hidden = false;
            setBusy(false);
            return;
        }
        submitCode(codes[0].text);
    } catch {
        feedback.textContent =
            "Не удалось прочитать QR-код на устройстве. Выберите другой снимок или разрешите обработку на сервере.";
        serverPhoto.hidden = false;
        setBusy(false);
    }
});

form.addEventListener("submit", () => setBusy(true));
window.addEventListener("pageshow", event => {
    if (!event.persisted) return;
    openScanner();
    form.reset();
    photoFile.value = "";
    serverPhoto.hidden = true;
    setBusy(false);
    feedback.textContent = "";
});

setBusy(false);
