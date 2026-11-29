import QrScanner from "./vendor/qr-scanner/qr-scanner.min.js";

const preferredCameraKey = "qrtrail-preferred-camera";

function preferredCamera() {
    try {
        return localStorage.getItem(preferredCameraKey);
    } catch {
        return null;
    }
}

function rememberCamera(deviceId) {
    try {
        localStorage.setItem(preferredCameraKey, deviceId);
    } catch {
        // Camera selection still works when storage is unavailable.
    }
}

function requestCamera(deviceId) {
    return navigator.mediaDevices.getUserMedia({
        audio: false,
        video: {
            ...(deviceId ? { deviceId: { exact: deviceId } } : { facingMode: { ideal: "environment" } }),
            width: { ideal: 1920 },
            height: { ideal: 1440 },
        },
    });
}

async function openPreferredCamera() {
    const savedDeviceId = preferredCamera();
    if (savedDeviceId) {
        try {
            return await requestCamera(savedDeviceId);
        } catch (error) {
            if (!["NotFoundError", "OverconstrainedError", "NotReadableError"].includes(error.name)) {
                throw error;
            }
        }
    }
    return requestCamera();
}

function drawFrame(video, canvas, limit) {
    if (video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) return false;

    const scale = Math.min(1, limit / Math.max(video.videoWidth, video.videoHeight));
    const width = Math.round(video.videoWidth * scale);
    const height = Math.round(video.videoHeight * scale);
    if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
    }
    canvas.getContext("2d", { alpha: false }).drawImage(video, 0, 0, width, height);
    return true;
}

function noQrFound(error) {
    return error === QrScanner.NO_QR_CODE_FOUND ||
        error === `Scanner error: ${QrScanner.NO_QR_CODE_FOUND}`;
}

export function setupCamera(startButton, submitCode, showFeedback) {
    const dialog = document.querySelector("#camera-dialog");
    const video = dialog.querySelector("video");
    const status = dialog.querySelector("#camera-status");
    const cameraChoice = dialog.querySelector("#camera-choice");
    const device = dialog.querySelector("#camera-device");
    const shutter = dialog.querySelector("#capture-photo");
    const modeButtons = [...dialog.querySelectorAll("[data-camera-mode]")];
    let camera = null;
    let mode = "auto";

    function syncControls() {
        device.disabled = !camera?.ready || Boolean(camera.capturing);
        shutter.disabled = device.disabled;
        for (const button of modeButtons) {
            button.disabled = Boolean(camera?.capturing);
            button.setAttribute("aria-pressed", String(button.dataset.cameraMode === mode));
        }
    }

    function setMode(nextMode) {
        mode = nextMode;
        if (camera) camera.readVersion += 1;
        syncControls();
        if (camera?.ready) {
            status.textContent = mode === "auto"
                ? "Поместите метку в центр кадра."
                : "Поместите метку в кадр и нажмите «Сделать снимок».";
        }
    }

    function stopStream(stream) {
        stream?.getTracks().forEach(track => track.stop());
    }

    function releaseCamera() {
        const previous = camera;
        camera = null;
        stopStream(previous?.stream);
        video.srcObject = null;
        previous?.decoder?.then(engine => {
            if (engine instanceof Worker) engine.terminate();
        }, () => {});
    }

    function closeCamera() {
        releaseCamera();
        cameraChoice.hidden = true;
        device.replaceChildren();
        if (dialog.open) dialog.close();
    }

    async function listCameras(session, activeId) {
        try {
            const inputs = (await navigator.mediaDevices.enumerateDevices())
                .filter(input => input.kind === "videoinput" && input.deviceId);
            if (camera !== session) return;
            cameraChoice.hidden = inputs.length < 2;
            device.replaceChildren(...inputs.map((input, index) =>
                new Option(input.label || `Камера ${index + 1}`, input.deviceId)
            ));
            device.value = activeId;
        } catch {
            // The current stream can still be used if a device list is unavailable.
        }
    }

    async function scanLive(session) {
        const canvas = document.createElement("canvas");
        while (camera === session) {
            if (mode === "auto" && !session.capturing && drawFrame(video, canvas, 1280)) {
                const version = session.readVersion;
                try {
                    session.decoder ??= QrScanner.createQrEngine();
                    const result = await QrScanner.scanImage(canvas, {
                        qrEngine: session.decoder,
                        returnDetailedScanResult: true,
                    });
                    if (camera === session && session.readVersion === version) {
                        submitCode(result.data);
                        return;
                    }
                } catch (error) {
                    if (camera === session && session.readVersion === version && !noQrFound(error)) {
                        setMode("photo");
                        status.textContent = "Автосканирование недоступно. Нажмите «Сделать снимок».";
                    }
                }
            }
            await new Promise(resolve => setTimeout(resolve, 125));
        }
    }

    async function startStream(deviceId) {
        releaseCamera();
        const session = { stream: null, ready: false, capturing: false, readVersion: 0 };
        camera = session;
        syncControls();
        status.textContent = "Подключаем камеру…";

        try {
            const stream = deviceId ? await requestCamera(deviceId) : await openPreferredCamera();
            if (camera !== session) {
                stopStream(stream);
                return;
            }
            session.stream = stream;
            video.srcObject = stream;
            await video.play();
            if (camera !== session) return;

            const [track] = stream.getVideoTracks();
            const activeId = track.getSettings().deviceId || deviceId;
            if (deviceId) rememberCamera(activeId);
            track.addEventListener("ended", () => {
                if (camera !== session) return;
                closeCamera();
                showFeedback("Камера отключилась. Включите её снова или выберите файл.");
            });
            session.ready = true;
            setMode(mode);
            void listCameras(session, activeId);
            void scanLive(session);
        } catch {
            if (camera !== session) return;
            releaseCamera();
            syncControls();
            if (deviceId) {
                device.disabled = false;
                status.textContent = "Выбранная камера недоступна. Выберите другую камеру.";
            } else {
                closeCamera();
                showFeedback("Не удалось включить камеру. Разрешите доступ в браузере или выберите файл.");
            }
        }
    }

    startButton.addEventListener("click", () => {
        if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
            showFeedback("Камере нужен защищённый адрес HTTPS. Пока можно выбрать файл.");
            return;
        }
        showFeedback("");
        setMode("auto");
        dialog.showModal();
        void startStream();
    });

    for (const button of modeButtons) {
        button.addEventListener("click", () => setMode(button.dataset.cameraMode));
    }

    device.addEventListener("change", () => {
        if (device.value) void startStream(device.value);
    });

    shutter.addEventListener("click", async () => {
        const session = camera;
        if (!session?.ready || session.capturing) return;

        const canvas = document.createElement("canvas");
        if (!drawFrame(video, canvas, 3200)) {
            status.textContent = "Кадр ещё не готов. Попробуйте ещё раз.";
            return;
        }
        session.capturing = true;
        session.readVersion += 1;
        syncControls();
        status.textContent = "Читаем QR-код на снимке…";
        try {
            const result = await QrScanner.scanImage(canvas, { returnDetailedScanResult: true });
            if (camera === session) submitCode(result.data);
        } catch {
            if (camera === session) {
                status.textContent = "Не удалось прочитать QR-код. Наведите камеру на метку и сделайте снимок снова.";
            }
        } finally {
            if (camera === session) {
                session.capturing = false;
                syncControls();
            }
        }
    });

    dialog.querySelector("#stop-camera").addEventListener("click", closeCamera);
    dialog.addEventListener("cancel", event => {
        event.preventDefault();
        closeCamera();
    });
    document.addEventListener("visibilitychange", () => {
        if (document.hidden && dialog.open) closeCamera();
    });
    window.addEventListener("pagehide", closeCamera);
    return closeCamera;
}
