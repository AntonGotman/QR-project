import { aimBounds, aimFrameRatio, selectAimedCode } from "./aim.js";
import { readQrCodes } from "./qr-decoder.js";

const preferredCameraKey = "qrtrail-preferred-camera";
const maxCameraSide = 1920;
const aimHint = "Поместите QR-код целиком в рамку.";
const ambiguousHint = "Несколько QR в рамке. Приблизьтесь.";
const photoRetryHint = "QR не считался. Поместите метку целиком в рамку.";
const unavailableCameraErrors = ["NotFoundError", "OverconstrainedError", "NotReadableError"];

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
    const video = {
        ...(deviceId ? { deviceId: { exact: deviceId } } : { facingMode: { ideal: "environment" } }),
        width: { ideal: maxCameraSide },
        height: { ideal: maxCameraSide },
        aspectRatio: { ideal: 1 },
    };
    if (navigator.mediaDevices.getSupportedConstraints?.().resizeMode) {
        video.resizeMode = { ideal: "none" };
    }
    return navigator.mediaDevices.getUserMedia({ audio: false, video });
}

async function videoInputs() {
    return (await navigator.mediaDevices.enumerateDevices())
        .filter(input => input.kind === "videoinput" && input.deviceId);
}

// Keep the develop branch's label-based priority. Camera numbering is device-specific.
function defaultLens(inputs) {
    const rear = inputs.map(input => ({
        input,
        name: input.label.toLowerCase(),
        facing: input.getCapabilities?.()?.facingMode ?? [],
    })).filter(({ name, facing }) =>
        (!facing.length || facing.includes("environment")) &&
        !/front|user-facing|selfie|ultra|tele|macro|depth|фронт|передн|селфи|сверх|теле|макро|\b0[.,][5-9]/.test(name)
    );
    const zero = rear.filter(({ name }) =>
        /(?:^|[^\p{L}\p{N}])(?:camera2?|камера)\s*[:#-]?\s*0(?![\p{L}\p{N}])/u.test(name)
    );
    if (zero.length === 1) return zero[0].input;

    const main = rear.filter(({ name, facing }) =>
        (facing.includes("environment") || /back|rear|environment|задн|тылов/.test(name)) &&
        /main|primary|standard|\b1(?:[.,]0)?\s*[x×]|основн|главн|wide/.test(name)
    );
    return main.length === 1 ? main[0].input : null;
}

function takeFrame(video, canvas) {
    const { videoWidth, videoHeight } = video;
    if (!videoWidth || !videoHeight || video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) {
        return null;
    }

    // Match the centered object-fit: cover crop in the square viewfinder.
    const cropSide = Math.min(videoWidth, videoHeight);
    const side = Math.min(cropSide, maxCameraSide);
    if (canvas.width !== side || canvas.height !== side) {
        canvas.width = side;
        canvas.height = side;
    }
    const context = canvas.getContext("2d", { alpha: false, willReadFrequently: true });
    const left = (videoWidth - cropSide) / 2;
    const top = (videoHeight - cropSide) / 2;
    context.drawImage(video, left, top, cropSide, cropSide, 0, 0, side, side);
    return {
        image: context.getImageData(0, 0, side, side),
        bounds: aimBounds(side),
    };
}

async function readTarget({ image, bounds }) {
    return selectAimedCode(await readQrCodes(image), bounds);
}

export function setupCamera(startButton, submitCode, showFeedback) {
    const dialog = document.querySelector("#camera-dialog");
    const video = dialog.querySelector("video");
    const frame = dialog.querySelector(".camera-frame");
    frame.style.width = `${aimFrameRatio * 100}%`;
    const status = dialog.querySelector("#camera-status");
    const cameraChoice = dialog.querySelector("#camera-choice");
    const device = dialog.querySelector("#camera-device");
    const shutter = dialog.querySelector("#capture-photo");
    const torch = dialog.querySelector("#camera-torch");
    const torchStatus = dialog.querySelector("#camera-torch-status");
    const modeButtons = [...dialog.querySelectorAll("[data-camera-mode]")];
    const closeButton = dialog.querySelector("#stop-camera");
    const isModal = dialog instanceof HTMLDialogElement;
    const entryHint = dialog.querySelector("#scanner-hint");
    let camera = null;
    let mode = "auto";

    function syncFrameVisibility() {
        frame.hidden = !video.srcObject || !video.videoWidth || !video.videoHeight;
    }

    function showStatus(message) {
        if (message === aimHint && localStorage.getItem("qrtrail-scan-hints") === "0") message = "";
        if (status.textContent !== message) status.textContent = message;
    }

    function resetTarget(session) {
        session.previousCode = null;
        session.readVersion += 1;
    }

    function syncControls() {
        device.disabled = !camera?.ready || Boolean(camera.capturing);
        shutter.disabled = device.disabled;
        shutter.hidden = !camera || mode !== "photo";
        startButton.hidden = Boolean(camera);
        if (!isModal) closeButton.hidden = !camera;
        status.hidden = !camera;
        entryHint.hidden = Boolean(camera) || localStorage.getItem("qrtrail-scan-hints") === "0";
        const torchSupported = Boolean(camera?.torchSupported);
        torch.disabled = !torchSupported || camera.torchPending || camera.capturing;
        torch.title = torchSupported ? "" : "Фонарик недоступен для этой камеры";
        torch.setAttribute("aria-pressed", String(Boolean(camera?.torchEnabled)));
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
            showStatus(mode === "auto" ? aimHint : "");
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
        torchStatus.hidden = true;
        torchStatus.textContent = "";
        syncControls();
        syncFrameVisibility();
    }

    function resetCamera() {
        releaseCamera();
        cameraChoice.hidden = true;
        device.replaceChildren();
        showStatus("");
    }

    async function listCameras(session, activeId) {
        try {
            const inputs = await videoInputs();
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

    async function openPreferredCamera(session) {
        const savedDeviceId = preferredCamera();
        if (savedDeviceId) {
            try {
                return await requestCamera(savedDeviceId);
            } catch (error) {
                if (!unavailableCameraErrors.includes(error.name)) throw error;
                if (camera !== session) return null;
            }
        }

        // The first request gives browsers permission to expose camera labels.
        const stream = await requestCamera();
        if (camera !== session) {
            stopStream(stream);
            return null;
        }
        session.stream = stream;
        const inputs = await videoInputs().catch(() => []);
        if (camera !== session) return null;

        const [track] = stream.getVideoTracks();
        const lens = defaultLens(inputs);
        if (!lens || lens.deviceId === track.getSettings().deviceId) return stream;

        // Mobile browsers may only support one open camera at a time.
        stopStream(stream);
        session.stream = null;
        try {
            return await requestCamera(lens.deviceId);
        } catch (error) {
            if (!unavailableCameraErrors.includes(error.name)) throw error;
            return camera === session ? requestCamera() : null;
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
                    showStatus("Авто недоступно. Сделайте снимок.");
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
            const stream = deviceId ? await requestCamera(deviceId) : await openPreferredCamera(session);
            if (camera !== session) {
                stopStream(stream);
                return;
            }
            session.stream = stream;
            video.srcObject = stream;
            await video.play();
            if (camera !== session) return;

            const [track] = stream.getVideoTracks();
            const settings = track.getSettings();
            const activeId = settings.deviceId || deviceId;
            if (deviceId) rememberCamera(activeId);
            track.addEventListener("ended", () => {
                if (camera !== session) return;
                resetCamera();
                showFeedback("Камера отключилась. Включите её снова или выберите файл.");
            });
            session.torchSupported = track.getCapabilities?.()?.torch === true;
            session.torchEnabled = settings.torch === true;
            session.ready = true;
            syncFrameVisibility();
            setMode(mode);
            followVideoFrames(session);
            void listCameras(session, activeId);
            void scanLive(session);
        } catch (error) {
            if (camera !== session) return;
            if (deviceId) {
                releaseCamera();
                device.disabled = false;
                showFeedback("Камера недоступна. Выберите другую или откройте файл.");
                return;
            }
            resetCamera();
            if (error.name === "NotAllowedError") {
                showFeedback("Доступ к камере отклонён. Разрешите доступ в браузере или выберите файл.");
            } else if (error.name === "NotFoundError") {
                showFeedback("Камера не найдена. Подключите камеру или выберите файл.");
            } else {
                showFeedback("Не удалось включить камеру. Попробуйте ещё раз или выберите файл.");
            }
        }
    }

    startButton.addEventListener("click", () => {
        if (!window.isSecureContext) {
            showFeedback("Камере нужен защищённый адрес HTTPS. Пока можно выбрать файл.");
            return;
        }
        if (!navigator.mediaDevices?.getUserMedia) {
            showFeedback("Камера недоступна в этом браузере. Можно выбрать файл.");
            return;
        }
        showFeedback("");
        void startStream();
        closeButton.focus();
    });

    for (const button of modeButtons) {
        button.addEventListener("click", () => setMode(button.dataset.cameraMode));
    }

    device.addEventListener("change", () => {
        if (!device.value) return;
        showFeedback("");
        void startStream(device.value);
    });

    torch.addEventListener("click", async () => {
        const session = camera;
        if (torch.disabled) return;

        const [track] = session.stream.getVideoTracks();
        const enabled = !session.torchEnabled;
        session.torchPending = true;
        torchStatus.hidden = true;
        syncControls();
        try {
            await track.applyConstraints({ advanced: [{ torch: enabled }] });
            if (camera === session) session.torchEnabled = enabled;
        } catch {
            if (camera === session) {
                torchStatus.hidden = false;
                torchStatus.textContent = "Не удалось переключить фонарик.";
            }
        } finally {
            if (camera === session) {
                session.torchPending = false;
                syncControls();
            }
        }
    });

    shutter.addEventListener("click", async () => {
        const session = camera;
        if (mode !== "photo" || !session?.ready || session.capturing) return;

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
            showStatus(ambiguous ? ambiguousHint : photoRetryHint);
        } catch {
            if (camera === session && session.readVersion === version) {
                showStatus("Кадр не обработан. Повторите снимок.");
            }
        } finally {
            if (camera === session) {
                session.capturing = false;
                syncControls();
                if (session.readVersion !== version) showStatus(aimHint);
            }
        }
    });

    video.addEventListener("resize", () => {
        syncFrameVisibility();
        if (camera) resetTarget(camera);
    });
    closeButton.addEventListener("click", () => {
        resetCamera();
        if (isModal) dialog.close();
        else startButton.focus();
    });
    dialog.addEventListener("cancel", event => {
        event.preventDefault();
        closeButton.click();
    });
    document.addEventListener("visibilitychange", () => {
        if (document.hidden && camera?.stream) resetCamera();
    });
    window.addEventListener("pagehide", resetCamera);
    syncControls();
    return resetCamera;
}
