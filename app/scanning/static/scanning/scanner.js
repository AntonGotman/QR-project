import QrScanner from "./vendor/qr-scanner/qr-scanner.min.js";

const startCamera = document.querySelector("#start-camera");
const chooseFile = document.querySelector("#choose-file");
const photoFile = document.querySelector("#photo-file");
const serverPhoto = document.querySelector("#server-photo");
const feedback = document.querySelector("#feedback");
const cameraDialog = document.querySelector("#camera-dialog");
const cameraView = document.querySelector("#camera-view");
const cameraStatus = document.querySelector("#camera-status");
const form = document.querySelector("#scan-form");

const maxPhotoBytes = 16 * 1024 * 1024;
const maxPhotoPixels = 50_000_000;
let camera = null;

function setBusy(busy) {
    startCamera.disabled = busy;
    chooseFile.disabled = busy;
    serverPhoto.disabled = busy;
}

function closeCamera() {
    const session = camera;
    camera = null;
    if (session) {
        session.video.srcObject?.getTracks().forEach(track => track.stop());
        session.video.srcObject = null;
        session.decoder.destroy();
        session.video.remove();
    }
    if (cameraDialog.open) cameraDialog.close();
}

function submitCode(code) {
    closeCamera();
    photoFile.value = "";
    feedback.textContent = "QR-код прочитан. Проверяем метку…";
    form.elements.code.value = code;
    form.requestSubmit();
}

startCamera.addEventListener("click", async () => {
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
        feedback.textContent = "Камере нужен защищённый адрес HTTPS. Пока можно выбрать файл.";
        return;
    }
    feedback.textContent = "";
    cameraStatus.textContent = "Подключаем камеру…";
    cameraDialog.showModal();

    const video = document.createElement("video");
    cameraView.append(video);
    const session = {
        video,
        decoder: new QrScanner(video, result => {
            if (camera === session) submitCode(result.data);
        }, {
            preferredCamera: "environment",
            returnDetailedScanResult: true,
            maxScansPerSecond: 8,
            onDecodeError: error => {
                if (camera !== session || error === QrScanner.NO_QR_CODE_FOUND) return;
                closeCamera();
                feedback.textContent = "Не удалось прочитать кадр. Включите камеру снова или выберите файл.";
            },
        }),
    };
    camera = session;
    try {
        await session.decoder.start();
        if (camera === session) cameraStatus.textContent = "Поместите метку в центр кадра.";
    } catch {
        if (camera !== session) return;
        closeCamera();
        feedback.textContent = "Не удалось включить камеру. Разрешите доступ в браузере или выберите файл.";
    }
});

document.querySelector("#stop-camera").addEventListener("click", closeCamera);
cameraDialog.addEventListener("cancel", event => {
    event.preventDefault();
    closeCamera();
});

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
window.addEventListener("pagehide", closeCamera);
window.addEventListener("pageshow", event => {
    if (!event.persisted) return;
    form.reset();
    photoFile.value = "";
    serverPhoto.hidden = true;
    setBusy(false);
    feedback.textContent = "";
});
