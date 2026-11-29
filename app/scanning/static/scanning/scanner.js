import { setupCamera } from "./camera.js";
import QrScanner from "./vendor/qr-scanner/qr-scanner.min.js";

const startCamera = document.querySelector("#start-camera");
const chooseFile = document.querySelector("#choose-file");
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
    serverPhoto.disabled = busy;
}

function submitCode(code) {
    closeCamera();
    photoFile.value = "";
    feedback.textContent = "QR-код прочитан. Проверяем метку…";
    form.elements.code.value = code;
    form.requestSubmit();
}

chooseFile.addEventListener("click", () => {
    photoFile.value = "";
    serverPhoto.hidden = true;
    feedback.textContent = "";
    photoFile.click();
});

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
        const scanRegion = { x: 0, y: 0, width, height };
        for (const limit of [1600, 3200]) {
            const scale = Math.min(1, limit / Math.max(width, height));
            scanRegion.downScaledWidth = Math.max(1, Math.round(width * scale));
            scanRegion.downScaledHeight = Math.max(1, Math.round(height * scale));
            try {
                return await QrScanner.scanImage(image, { scanRegion, returnDetailedScanResult: true });
            } catch {
                if (scale === 1) break;
            }
        }
        throw new Error("QR-код не найден.");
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
        const result = await readPhoto(file);
        if (!result) {
            feedback.textContent = "Разрешение больше 50 Мп. Обрежьте снимок вокруг метки.";
            setBusy(false);
            return;
        }
        submitCode(result.data);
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
    form.reset();
    photoFile.value = "";
    serverPhoto.hidden = true;
    setBusy(false);
    feedback.textContent = "";
});

setBusy(false);
