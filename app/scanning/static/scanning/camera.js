import { aimBounds, scaleBounds, selectAimedCode } from "./aim.js";
import { readQrCodes } from "./qr-decoder.js";

const preferredCameraKey = "qrtrail-preferred-camera";
const maxCameraSide = 1920;
const aimHint = "Поместите QR-код целиком в рамку и наведите прицел на метку.";
const ambiguousHint = "Несколько QR-кодов в рамке. Приблизьтесь к нужной метке";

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

function takeFrame(video, canvas) {
    const { videoWidth, videoHeight } = video;
    if (!videoWidth || !videoHeight || video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) {
        return null;
    }

    const scale = Math.min(1, maxCameraSide / Math.max(videoWidth, videoHeight));
    const width = Math.round(videoWidth * scale);
    const height = Math.round(videoHeight * scale);
    if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
    }
    const context = canvas.getContext("2d", { alpha: false, willReadFrequently: true });
    context.drawImage(video, 0, 0, width, height);
    return {
        image: context.getImageData(0, 0, width, height),
        bounds: scaleBounds(aimBounds(videoWidth, videoHeight), width / videoWidth, height / videoHeight),
    };
}

async function readTarget({ image, bounds }) {
    // An entire video frame lets the decoder report a second QR that crosses the visible square.
    return selectAimedCode(await readQrCodes(image), bounds);
}

export function setupCamera(startButton, submitCode, showFeedback) {
    const dialog = document.querySelector("#camera-dialog");
    const video = dialog.querySelector("video");
    const viewfinder = dialog.querySelector(".camera-viewfinder");
    const frame = dialog.querySelector(".camera-frame");
    const status = dialog.querySelector("#camera-status");
    const cameraChoice = dialog.querySelector("#camera-choice");
    const device = dialog.querySelector("#camera-device");
    const shutter = dialog.querySelector("#capture-photo");
    const modeButtons = [...dialog.querySelectorAll("[data-camera-mode]")];
    let camera = null;
    let mode = "auto";

    function positionFrame() {
        const { videoWidth, videoHeight } = video;
        const { width, height } = viewfinder.getBoundingClientRect();
        frame.hidden = !video.srcObject || !videoWidth || !videoHeight || !width || !height;
        if (frame.hidden) return;

        const bounds = aimBounds(videoWidth, videoHeight);
        const scale = Math.min(width / videoWidth, height / videoHeight);
        frame.style.width = `${(bounds.right - bounds.left) * scale}px`;
    }

    function showStatus(message) {
        if (status.textContent !== message) status.textContent = message;
    }

    function resetTarget(session) {
        session.previousCode = null;
        session.readVersion += 1;
    }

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
        if (camera) resetTarget(camera);
        syncControls();
        if (camera?.ready) {
            showStatus(mode === "auto" ? aimHint : `${aimHint} Затем нажмите «Сделать снимок».`);
        }
    }

    function stopStream(stream) {
        stream?.getTracks().forEach(track => track.stop());
    }

    function releaseCamera() {
        const previous = camera;
        camera = null;
        if (previous?.frameCallback != null) video.cancelVideoFrameCallback(previous.frameCallback);
        stopStream(previous?.stream);
        video.srcObject = null;
        positionFrame();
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

    function followVideoFrames(session) {
        if (!video.requestVideoFrameCallback) return;

        function onFrame(_, metadata) {
            if (camera !== session) return;
            session.presentedFrame = metadata.presentedFrames;
            session.frameCallback = video.requestVideoFrameCallback(onFrame);
        }

        session.frameCallback = video.requestVideoFrameCallback(onFrame);
    }

    async function scanLive(session) {
        const canvas = document.createElement("canvas");
        while (camera === session) {
            await new Promise(resolve => setTimeout(resolve, 125));
            if (camera !== session || mode !== "auto" || session.capturing) continue;
            const frameId = video.requestVideoFrameCallback ? session.presentedFrame : video.currentTime;
            if (frameId === session.lastReadFrame) continue;
            const shot = takeFrame(video, canvas);
            if (!shot) continue;

            session.lastReadFrame = frameId;
            const version = session.readVersion;
            try {
                const { text, ambiguous } = await readTarget(shot);
                if (camera !== session || session.readVersion !== version) continue;

                if (text && text === session.previousCode) {
                    submitCode(text);
                    return;
                }
                session.previousCode = text || null;
                showStatus(ambiguous ? ambiguousHint : aimHint);
            } catch {
                if (camera === session && session.readVersion === version) {
                    setMode("photo");
                    showStatus("Автосканирование недоступно. Нажмите «Сделать снимок».");
                }
            }
        }
    }

    async function startStream(deviceId) {
        releaseCamera();
        const session = {
            stream: null, ready: false, capturing: false, readVersion: 0,
            presentedFrame: null, lastReadFrame: null, previousCode: null,
        };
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
            positionFrame();
            setMode(mode);
            followVideoFrames(session);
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

        const shot = takeFrame(video, document.createElement("canvas"));
        if (!shot) {
            showStatus("Кадр ещё не готов. Попробуйте ещё раз.");
            return;
        }
        session.capturing = true;
        resetTarget(session);
        const version = session.readVersion;
        syncControls();
        showStatus("Читаем QR-код на снимке…");
        try {
            const { text, ambiguous } = await readTarget(shot);
            if (camera !== session || session.readVersion !== version) return;
            if (text) {
                submitCode(text);
                return;
            }
            showStatus(ambiguous ? ambiguousHint : `${aimHint} Сделайте снимок снова.`);
        } catch {
            if (camera === session && session.readVersion === version) {
                showStatus("Не удалось обработать кадр. Сделайте снимок снова.");
            }
        } finally {
            if (camera === session) {
                session.capturing = false;
                syncControls();
                if (session.readVersion !== version) showStatus(aimHint);
            }
        }
    });

    new ResizeObserver(positionFrame).observe(viewfinder);
    video.addEventListener("resize", () => {
        positionFrame();
        if (camera) resetTarget(camera);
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
