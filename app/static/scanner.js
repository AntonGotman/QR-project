const reader = document.querySelector(".qr-reader");
const form = document.querySelector("#result");
const video = reader.querySelector("#camera");
const preview = reader.querySelector("#camera-preview");
const start = reader.querySelector("#scan");
const capture = reader.querySelector("#capture");
const choice = reader.querySelector("#camera-choice");
const device = reader.querySelector("#camera-device");
const feedback = reader.querySelector("#feedback");
const liveHint = "Ищем QR-код по всему кадру. Можно также нажать «Снять кадр».";
let camera = null;
let uploading = null;
let submitted = false;
let preferredCamera;
try {
  preferredCamera = sessionStorage.getItem("qr-camera-device");
} catch { /* Storage may be disabled in the browser. */ }

function stopCamera() {
  if (camera) {
    camera.worker?.terminate();
    camera.stream?.getTracks().forEach(track => track.stop());
    camera = null;
  }
  video.srcObject = null;
  preview.hidden = true;
  choice.hidden = true;
  capture.disabled = true;
  start.hidden = false;
}

function submitCode(code) {
  if (submitted) return;
  submitted = true;
  stopCamera();
  feedback.textContent = "QR-код прочитан.";
  form.elements.code.value = code;
  form.requestSubmit();
}

async function autoScan(session) {
  try {
    // Use the bundled decoder on every browser, including phones without BarcodeDetector.
    const [{ default: QrScanner }, { createWorker }] = await Promise.all([
      import("./vendor/qr-scanner/qr-scanner.min.js"),
      import("./vendor/qr-scanner/qr-scanner-worker.min.js"),
    ]);
    if (camera !== session) return;
    session.worker = createWorker();
    const canvas = document.createElement("canvas");
    while (camera === session) {
      if (!uploading && video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA) {
        const scale = Math.min(1, 1280 / Math.max(video.videoWidth, video.videoHeight));
        try {
          const result = await QrScanner.scanImage(video, {
            qrEngine: session.worker, canvas, returnDetailedScanResult: true,
            scanRegion: {
              downScaledWidth: Math.round(video.videoWidth * scale),
              downScaledHeight: Math.round(video.videoHeight * scale),
            },
          });
          if (camera === session && !uploading) submitCode(result.data);
        } catch (error) {
          if (error !== QrScanner.NO_QR_CODE_FOUND) throw error;
        }
      }
      await new Promise(resolve => setTimeout(resolve, 150));
    }
  } catch {
    if (camera === session && !uploading) {
      feedback.textContent = "Автосканирование недоступно. Нажмите «Снять кадр».";
    }
  }
}

async function listCameras(session, track) {
  const devices = (await navigator.mediaDevices.enumerateDevices())
    .filter(input => input.kind === "videoinput" && input.deviceId);
  if (camera !== session || devices.length < 2) return;
  device.replaceChildren(...devices.map((input, i) => new Option(input.label || `Камера ${i + 1}`, input.deviceId)));
  device.value = track.getSettings().deviceId || "";
  choice.hidden = false;
}

async function openCamera(deviceId) {
  stopCamera();
  const session = {};
  camera = session;
  start.hidden = true;
  preview.hidden = false;
  feedback.textContent = "Подключаем камеру…";
  try {
    const constraints = deviceId ? { deviceId: { exact: deviceId } } : { facingMode: { ideal: "environment" } };
    if (!deviceId && preferredCamera) {
      // Skip this preference automatically if the previously chosen camera is disconnected.
      constraints.advanced = [{ deviceId: { exact: preferredCamera } }];
    }
    const stream = await navigator.mediaDevices.getUserMedia({
      video: { ...constraints, width: { ideal: 1920 }, height: { ideal: 1080 } }, audio: false,
    });
    if (camera !== session) {
      stream.getTracks().forEach(track => track.stop());
      return;
    }
    session.stream = stream;
    const track = stream.getVideoTracks()[0];
    track.addEventListener("ended", () => {
      if (camera !== session) return;
      stopCamera();
      feedback.textContent = "Камера отключилась. Подключите её снова или выберите фото.";
    });
    const capabilities = track.getCapabilities?.() || {};
    const advanced = [];
    if (capabilities.focusMode?.includes("continuous")) advanced.push({ focusMode: "continuous" });
    if (capabilities.zoom?.min <= 1 && capabilities.zoom.max >= 1) advanced.push({ zoom: 1 });
    if (advanced.length) track.applyConstraints({ advanced }).catch(() => {});
    video.srcObject = stream;
    await video.play();
    if (camera !== session) return;
    if (deviceId) {
      preferredCamera = deviceId;
      try {
        sessionStorage.setItem("qr-camera-device", deviceId);
      } catch { /* The preference still applies on this page. */ }
    }
    capture.disabled = false;
    feedback.textContent = liveHint;
    autoScan(session);
    listCameras(session, track).catch(() => {});
  } catch (error) {
    if (camera !== session) return;
    stopCamera();
    feedback.textContent = error.name === "NotAllowedError"
      ? "Доступ к камере закрыт. Разрешите его в браузере или нажмите «Выбрать фото»."
      : "Не удалось открыть камеру. Проверьте подключение камеры или нажмите «Выбрать фото».";
  }
}

async function readPhoto(getPhoto) {
  if (submitted || uploading) return;
  const request = new AbortController();
  uploading = request;
  const timeout = setTimeout(() => request.abort(), 60000);
  const buttons = reader.querySelectorAll("button:not(:disabled), select:not(:disabled)");
  buttons.forEach(control => { control.disabled = true; });
  feedback.textContent = "Отправляем фото на сервер для распознавания…";
  try {
    const photo = await getPhoto();
    if (!photo) throw new Error("Кадр ещё не готов. Попробуйте ещё раз.");
    if (photo.size > 16 * 1024 * 1024) throw new Error("Фото больше 16 МБ. Обрежьте снимок вокруг метки.");
    const data = new FormData();
    data.append("photo", photo, photo.name || "camera.jpg");
    const response = await fetch(reader.dataset.photoUrl, {
      method: "POST", body: data, signal: request.signal,
      headers: { "X-CSRFToken": form.elements.csrfmiddlewaretoken.value },
    });
    if (response.redirected || response.status === 403) throw new Error("Обновите страницу и проверьте вход в аккаунт.");
    const result = await response.json();
    if (!response.ok || typeof result.code !== "string") {
      throw new Error(result.error || "Сервер не смог обработать фото. Попробуйте ещё раз.");
    }
    if (uploading === request) submitCode(result.code);
  } catch (error) {
    if (uploading === request) {
      feedback.textContent = error instanceof TypeError || error instanceof SyntaxError || error.name === "AbortError"
        ? "Не удалось получить ответ от сервера. Проверьте связь и повторите снимок."
        : error.message;
    }
  } finally {
    clearTimeout(timeout);
    if (uploading === request) uploading = null;
    buttons.forEach(control => { control.disabled = false; });
  }
}

function selectPhoto(buttonId, inputId) {
  const input = reader.querySelector(inputId);
  reader.querySelector(buttonId).addEventListener("click", () => {
    stopCamera();
    feedback.textContent = "";
    input.click();
  });
  input.addEventListener("change", () => {
    const photo = input.files[0];
    input.value = "";
    if (photo) readPhoto(() => photo);
  });
}

selectPhoto("#take-photo", "#native-photo");
selectPhoto("#choose-photo", "#photo-file");
start.addEventListener("click", () => openCamera());
device.addEventListener("change", () => openCamera(device.value));
reader.querySelector("#stop-camera").addEventListener("click", () => {
  stopCamera();
  feedback.textContent = "Камера выключена.";
});
capture.addEventListener("click", () => readPhoto(() => {
  const canvas = document.createElement("canvas");
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  if (!canvas.width || !canvas.height) return null;
  canvas.getContext("2d").drawImage(video, 0, 0);
  return new Promise(resolve => canvas.toBlob(resolve, "image/jpeg", 0.94));
}));

window.addEventListener("pagehide", () => {
  stopCamera();
  uploading?.abort();
  uploading = null;
});
window.addEventListener("pageshow", event => {
  if (event.persisted) {
    submitted = false;
    feedback.textContent = "";
  }
});
