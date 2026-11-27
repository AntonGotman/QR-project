const reader = document.querySelector(".qr-reader");
const form = document.querySelector("#result");
const video = reader.querySelector("#camera");
const preview = reader.querySelector("#camera-preview");
const start = reader.querySelector("#scan");
const capture = reader.querySelector("#capture");
const choice = reader.querySelector("#camera-choice");
const device = reader.querySelector("#camera-device");
const torch = reader.querySelector("#camera-torch");
const feedback = reader.querySelector("#feedback");
const retry = reader.querySelector("#server-photo");
const photoButtons = [reader.querySelector("#choose-photo")];
const cameraStatus = reader.querySelector("#camera-status");
const torchLabel = reader.querySelector("#torch-label");
const modes = [...preview.querySelectorAll("[data-camera-mode]")];
const cameraInfo = reader.querySelector("#camera-info");
let audioContext = null;
let soundEnabled = true;
try { soundEnabled = localStorage.getItem("qr-scan-sound") !== "off"; } catch {}
function primeSound() {
  if (!soundEnabled) return;
  try {
    const Audio = window.AudioContext || window.webkitAudioContext;
    if (!Audio) return;
    audioContext ||= new Audio();
    if (audioContext.state === "suspended") audioContext.resume().catch(() => {});
  } catch {}
}
reader.addEventListener("pointerdown", primeSound, { passive: true });
reader.addEventListener("keydown", primeSound);
function signalRead() {
  try { if (localStorage.getItem("qr-scan-vibration") !== "off") navigator.vibrate?.(60); } catch {}
  if (!soundEnabled || audioContext?.state !== "running") return;
  try {
    const oscillator = audioContext.createOscillator();
    const gain = audioContext.createGain();
    const now = audioContext.currentTime;
    oscillator.type = "sine"; oscillator.frequency.setValueAtTime(880, now);
    gain.gain.setValueAtTime(0.07, now); gain.gain.exponentialRampToValueAtTime(0.001, now + 0.12);
    oscillator.connect(gain); gain.connect(audioContext.destination);
    oscillator.start(now); oscillator.stop(now + 0.13);
  } catch {}
}
let cameraMode = "auto";
const photoHint = (window.uiText?.("Поместите одну метку в квадрат и нажмите кнопку съёмки.") ?? "Поместите одну метку в квадрат и нажмите кнопку съёмки.");
function setFeedback(message, kind = "") {
  message = window.uiText?.(message) ?? message;
  feedback.dataset.kind = kind;
  cameraStatus.dataset.kind = kind;
  if (feedback.textContent !== message) feedback.textContent = message;
  if (cameraStatus.textContent !== message) cameraStatus.textContent = message;
}
function setMode(mode) {
  cameraMode = mode;
  modes.forEach(button => button.setAttribute("aria-pressed", String(button.dataset.cameraMode === mode)));
  if (camera?.ready && !camera.capturing) {
    setFeedback(mode === "auto" ? liveHint : photoHint);
    if (mode === "auto" && camera.autoFailed) { camera.autoFailed = false; autoScan(camera); }
  }
}
modes.forEach(button => button.addEventListener("click", () => setMode(button.dataset.cameraMode)));
const liveHint = (window.uiText?.("Поместите одну метку в квадрат. Код распознаётся автоматически.") ?? "Поместите одну метку в квадрат. Код распознаётся автоматически.");
const MAX_PHOTO = 16 * 1024 * 1024;
let camera = null;
let operation = null;
let pendingPhoto = null;
let submitted = false;
let submitTimer = null;
let decoderPromise;
const CAMERA_PREFERENCE_KEY = "qr-camera-explicit-device-v4";
let chosenCameraId = null;
try { chosenCameraId = localStorage.getItem(CAMERA_PREFERENCE_KEY); } catch {}

function rememberCamera(id) {
  chosenCameraId = id;
  try { localStorage.setItem(CAMERA_PREFERENCE_KEY, id); } catch {}
}

function decoder() {
  if (!decoderPromise) {
    decoderPromise = Promise.all([
      import("./vendor/qr-scanner/qr-scanner.min.js"),
      import("./vendor/qr-scanner/qr-scanner-worker.min.js"),
    ]).catch(error => { decoderPromise = null; throw error; });
  }
  return decoderPromise;
}

async function makeEngine(session) {
  const [{ default: QrScanner }, { createWorker }] = await decoder();
  if (session.cancelled) return null;
  let native = null;
  try {
    if (window.BarcodeDetector &&
        (await BarcodeDetector.getSupportedFormats()).includes("qr_code")) {
      native = new BarcodeDetector({ formats: ["qr_code"] });
    }
  } catch { /* The bundled worker remains available. */ }
  if (session.cancelled) return null;
  return { QrScanner, native, createWorker, worker: null };
}

function dispose(session) {
  if (!session) return;
  session.cancelled = true;
  session.engine?.worker?.terminate();
  session.controller?.abort();
}

async function detect(canvas, engine) {
  if (engine.native) {
    try {
      const results = await engine.native.detect(canvas);
      if (results.length > 1) return { multiple: true };
      if (results.length === 1 && results[0].rawValue) return { code: results[0].rawValue };
    } catch { engine.native = null; }
  }
  if (engine.cancelled) return {};
  if (!engine.worker) {
    engine.worker = engine.createWorker();
    engine.worker.postMessage({ id: -1, type: "inversionMode", data: "both" });
  }
  try {
    const result = await engine.QrScanner.scanImage(canvas, {
      qrEngine: engine.worker, returnDetailedScanResult: true,
    });
    return { code: result.data };
  } catch (error) {
    if (error !== engine.QrScanner.NO_QR_CODE_FOUND) throw error;
    return {};
  }
}

function clearFallback() {
  pendingPhoto = null;
  retry.hidden = true;
}

function syncControls() {
  const busy = Boolean(operation) || submitted || Boolean(camera?.capturing);
  modes.forEach(button => { button.disabled = busy; });
  start.disabled = busy;
  capture.disabled = busy || !camera?.ready;
  device.disabled = busy;
  torch.disabled = busy || !camera?.ready || Boolean(camera?.torchBusy);
  photoButtons.forEach(button => { button.disabled = busy; });
  retry.disabled = busy;
}

function stopCamera() {
  const session = camera;
  camera = null;
  if (session) {
    if (session.engine) session.engine.cancelled = true;
    dispose(session);
    session.stream?.getTracks().forEach(track => track.stop());
  }
  video.pause();
  video.srcObject = null;
  cameraInfo.textContent = "";
  cameraInfo.hidden = true;
  if (preview.open) preview.close();
  preview.hidden = true;
  document.body.classList.remove("qr-camera-open");
  choice.hidden = true;
  torch.hidden = true;
  torch.setAttribute("aria-pressed", "false");
  torch.setAttribute("aria-label", (window.uiText?.("Включить фонарик") ?? "Включить фонарик"));
  torchLabel.textContent = (window.uiText?.("Фонарик") ?? "Фонарик");
  start.hidden = false;
  syncControls();
}

function submitCode(code) {
  if (submitted || typeof code !== "string" || !code.trim()) return;
  submitted = true;
  clearFallback();
  stopCamera();
  setFeedback((window.uiText?.("QR-код прочитан. Проверяем метку…") ?? "QR-код прочитан. Проверяем метку…"), "success");
  signalRead();
  form.elements.code.value = code;
  // Give the local acknowledgement one short render interval before submitting.
  submitTimer = setTimeout(() => {
    submitTimer = null;
    if (submitted && !document.hidden) form.requestSubmit();
    else if (submitted) { submitted = false; syncControls(); }
  }, 160);
}

function drawFrame(source, canvas, limit, square = false) {
  const width = source.videoWidth || source.naturalWidth || source.width;
  const height = source.videoHeight || source.naturalHeight || source.height;
  if (!width || !height) return false;
  const sw = square ? Math.min(width, height) : width;
  const sh = square ? sw : height;
  const sx = (width - sw) / 2;
  const sy = (height - sh) / 2;
  const scale = Math.min(1, limit / Math.max(sw, sh));
  canvas.width = Math.max(1, Math.round(sw * scale));
  canvas.height = Math.max(1, Math.round(sh * scale));
  const context = canvas.getContext("2d", { alpha: false });
  context.fillStyle = "#fff";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(source, sx, sy, sw, sh, 0, 0, canvas.width, canvas.height);
  return true;
}

async function autoScan(session) {
  try {
    const canvas = document.createElement("canvas");
    let frame = 0;
    while (camera === session && !submitted) {
      if (cameraMode === "auto" && !session.capturing && !operation && video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA) {
        if (!session.engine) session.engine = await makeEngine(session);
        if (camera !== session || !session.engine) return;
        if (cameraMode !== "auto" || session.capturing) continue;
        if (drawFrame(video, canvas, ++frame % 5 === 0 ? 1920 : 1280, true)) {
          const result = await detect(canvas, session.engine);
          if (camera !== session) return;
          if (cameraMode !== "auto" || session.capturing || operation) continue;
          if (result.multiple) setFeedback((window.uiText?.("В кадре несколько QR-кодов. Оставьте одну метку.") ?? "В кадре несколько QR-кодов. Оставьте одну метку."));
          else if (result.code) { submitCode(result.code); return; }
          else setFeedback(liveHint);
        }
      }
      await new Promise(resolve => setTimeout(resolve, 120));
    }
  } catch {
    if (camera === session) {
      setMode("photo");
      setFeedback((window.uiText?.("Автосканирование недоступно. Нажмите кнопку съёмки.") ?? "Автосканирование недоступно. Нажмите кнопку съёмки."));
      if (session.engine) { session.engine.cancelled = true; session.engine.worker?.terminate(); session.engine = null; }
      // Keep the camera usable; a new automatic mode can retry on a fresh decoder.
      session.autoFailed = true;
    }
  }
}

async function listCameras(session, track) {
  const devices = (await navigator.mediaDevices.enumerateDevices())
    .filter(input => input.kind === "videoinput" && input.deviceId);
  if (camera !== session || devices.length < 2) return;
  device.replaceChildren(...devices.map((input, i) => new Option(input.label || (window.uiText?.("Камера ") ?? "Камера ") + (i + 1), input.deviceId)));
  device.value = track.getSettings().deviceId || "";
  choice.hidden = false;
}

function cameraError(error) {
  switch (error?.name) {
    case "NotAllowedError": return (window.uiText?.("Доступ к камере закрыт. Разрешите его в настройках сайта или выберите фото.") ?? "Доступ к камере закрыт. Разрешите его в настройках сайта или выберите фото.");
    case "NotFoundError": return (window.uiText?.("Камера не найдена. Выберите фотографию.") ?? "Камера не найдена. Выберите фотографию.");
    case "NotReadableError": return (window.uiText?.("Камера занята или недоступна. Закройте другие приложения и повторите.") ?? "Камера занята или недоступна. Закройте другие приложения и повторите.");
    case "OverconstrainedError": return (window.uiText?.("Выбранная камера недоступна. Попробуйте включить камеру заново.") ?? "Выбранная камера недоступна. Попробуйте включить камеру заново.");
    default: return (window.uiText?.("Не удалось открыть камеру. Попробуйте системную камеру или галерею.") ?? "Не удалось открыть камеру. Попробуйте системную камеру или галерею.");
  }
}

// Prefer an explicitly selected camera, then the ordinary rear Camera 0
// reported by Android, then a uniquely identified main rear lens.
// Camera numbering is not standardized: never infer Camera 0 from list position.
function isCameraZero(label = "") {
  const name = label.toLowerCase();
  return /(?:^|[^\p{L}\p{N}])(?:camera|камера)\s*[:#-]?\s*0(?!\d)/u.test(name) &&
    !/front|user-facing|selfie|ultra|tele|macro|depth|фронт|передн|селфи|сверх|теле|макро/.test(name);
}

function preferredLens(devices) {
  const videoInputs = devices.filter(input => input.kind === "videoinput" && input.deviceId);
  const remembered = videoInputs.find(input => input.deviceId === chosenCameraId);
  if (remembered) return remembered;
  const zero = videoInputs.filter(input => isCameraZero(input.label));
  if (zero.length === 1) return zero[0];
  const main = videoInputs.filter(input => mainRearLens(input.label));
  return main.length === 1 ? main[0] : null;
}

function mainRearLens(label = "") {
  const name = label.toLowerCase();
  return /back|rear|environment|задн|тылов/.test(name) &&
    /main|primary|standard|1[.,]?0?\s*[x×]|основн|главн|wide/.test(name) &&
    !/ultra|tele|macro|depth|front|сверх|теле|макро|фронт|\b0[.,][5-9]/.test(name);
}

function videoConstraints(deviceId) {
  const portrait = window.matchMedia("(orientation: portrait)").matches;
  const constraints = {
    ...(deviceId ? { deviceId: { exact: deviceId } } : { facingMode: { ideal: "environment" } }),
    width: { ideal: portrait ? 1440 : 1920 },
    height: { ideal: portrait ? 1920 : 1440 },
    aspectRatio: { ideal: portrait ? 3 / 4 : 4 / 3 },
  };
  if (navigator.mediaDevices.getSupportedConstraints?.().resizeMode) {
    constraints.resizeMode = { ideal: "none" };
  }
  return constraints;
}

async function acquireCamera(session, deviceId) {
  const request = id => navigator.mediaDevices.getUserMedia({ video: videoConstraints(id), audio: false });
  let stream = await request(deviceId);
  if (camera !== session) { stream.getTracks().forEach(track => track.stop()); return null; }
  session.stream = stream;
  if (deviceId) return stream;
  let devices;
  try { devices = await navigator.mediaDevices.enumerateDevices(); } catch { return stream; }
  if (camera !== session) return null;
  const track = stream.getVideoTracks()[0];
  const currentId = track.getSettings().deviceId;
  const preferred = preferredLens(devices);
  if (!preferred || preferred.deviceId === currentId) return stream;
  stream.getTracks().forEach(item => item.stop());
  try { stream = await request(preferred.deviceId); }
  catch (error) {
    if (camera !== session) return null;
    stream = await request();
  }
  if (camera !== session) { stream.getTracks().forEach(item => item.stop()); return null; }
  session.stream = stream;
  return stream;
}

function showCameraInfo(session) {
  if (camera !== session) return;
  const settings = session.track.getSettings();
  const zoom = typeof settings.zoom === "number" ? " · " + Number(settings.zoom.toFixed(2)) + "×" : "";
  const resolution = video.videoWidth && video.videoHeight ? " · " + video.videoWidth + "×" + video.videoHeight : "";
  cameraInfo.textContent = (session.track.label || (window.uiText?.("Камера") ?? "Камера")) + zoom + resolution;
  cameraInfo.hidden = false;
}

async function openCamera(deviceId) {
  if (submitted || operation) return;
  stopCamera();
  clearFallback();
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
    setFeedback((window.uiText?.("Для живой камеры нужен HTTPS (или localhost). Можно сфотографировать метку или выбрать фото.") ?? "Для живой камеры нужен HTTPS (или localhost). Можно сфотографировать метку или выбрать фото."));
    return;
  }
  const session = {};
  camera = session;
  preview.hidden = false;
  setFeedback((window.uiText?.("Подключаем камеру…") ?? "Подключаем камеру…"));
  try {
    preview.showModal();
    document.body.classList.add("qr-camera-open");
    const stream = await acquireCamera(session, deviceId);
    if (!stream || camera !== session) return;
    const track = stream.getVideoTracks()[0];
    track.addEventListener("ended", () => {
      if (camera !== session) return;
      stopCamera();
      setFeedback((window.uiText?.("Камера отключилась. Подключите её снова или выберите фото.") ?? "Камера отключилась. Подключите её снова или выберите фото."));
    });
    const capabilities = track.getCapabilities?.() || {};
    session.optics = [];
    if (capabilities.focusMode?.includes("continuous")) session.optics.push({ focusMode: "continuous" });
    const zoom = capabilities.zoom;
    if (Number.isFinite(zoom?.min) && Number.isFinite(zoom?.max)) {
      // 1x where supported; otherwise use the nearest value to 1x.
      session.optics.push({ zoom: Math.max(zoom.min, Math.min(zoom.max, 1)) });
    }
    if (session.optics.length) {
      try { await track.applyConstraints({ advanced: session.optics }); } catch {}
    }
    if (camera !== session) return;
    video.srcObject = stream;
    await video.play();
    if (camera !== session) return;
    session.ready = true;
    session.track = track;
    // Persist only a successful explicit selection; never persist automatic fallbacks.
    if (deviceId) rememberCamera(track.getSettings().deviceId || deviceId);
    torch.hidden = !capabilities.torch;
    showCameraInfo(session);
    syncControls();
    setMode(cameraMode);
    autoScan(session);
    listCameras(session, track).catch(() => {});
  } catch (error) {
    if (camera !== session) return;
    stopCamera();
    setFeedback(cameraError(error), "error");
  }
}

torch.addEventListener("click", async () => {
  const session = camera;
  if (!session?.ready || session.torchBusy) return;
  session.torchBusy = true;
  syncControls();
  const enabled = !session.torchOn;
  try {
    await session.track.applyConstraints({ advanced: [...session.optics, { torch: enabled }] });
    if (camera !== session) return;
    session.torchOn = enabled;
    torch.setAttribute("aria-pressed", String(enabled));
    torchLabel.textContent = enabled ? (window.uiText?.("Фонарик вкл.") ?? "Фонарик вкл.") : (window.uiText?.("Фонарик") ?? "Фонарик");
    torch.setAttribute("aria-label", enabled ? (window.uiText?.("Выключить фонарик") ?? "Выключить фонарик") : (window.uiText?.("Включить фонарик") ?? "Включить фонарик"));
    showCameraInfo(session);
  } catch {
    if (camera === session) setFeedback((window.uiText?.("Фонарик недоступен на этой камере.") ?? "Фонарик недоступен на этой камере."));
  } finally {
    session.torchBusy = false;
    syncControls();
  }
});

async function loadImage(photo) {
  const url = URL.createObjectURL(photo);
  try {
    const image = new Image();
    await new Promise((resolve, reject) => {
      image.onload = resolve;
      image.onerror = () => reject(new Error((window.uiText?.("Браузер не может открыть этот формат.") ?? "Браузер не может открыть этот формат.")));
      image.src = url;
    });
    return image;
  } finally { URL.revokeObjectURL(url); }
}

async function readPhoto(photo) {
  if (!photo || submitted || operation) return;
  stopCamera();
  clearFallback();
  if (photo.size > MAX_PHOTO) {
    setFeedback((window.uiText?.("Фото больше 16 МБ. Обрежьте снимок вокруг метки.") ?? "Фото больше 16 МБ. Обрежьте снимок вокруг метки."));
    return;
  }
  const job = {};
  operation = job;
  syncControls();
  setFeedback((window.uiText?.("Распознаём фото на устройстве…") ?? "Распознаём фото на устройстве…"));
  try {
    const image = await loadImage(photo);
    if (job.cancelled) return;
    if (image.naturalWidth * image.naturalHeight > 50_000_000) {
      setFeedback((window.uiText?.("Разрешение больше 50 Мп. Обрежьте снимок вокруг метки.") ?? "Разрешение больше 50 Мп. Обрежьте снимок вокруг метки."));
      return;
    }
    job.engine = await makeEngine(job);
    if (!job.engine || job.cancelled) return;
    const canvas = document.createElement("canvas");
    for (const limit of [1600, 3200]) {
      if (!drawFrame(image, canvas, limit)) throw new Error((window.uiText?.("Пустое изображение.") ?? "Пустое изображение."));
      const result = await detect(canvas, job.engine);
      if (job.cancelled || operation !== job) return;
      if (result.multiple) {
        setFeedback((window.uiText?.("На фото несколько QR-кодов. Оставьте одну метку.") ?? "На фото несколько QR-кодов. Оставьте одну метку."), "error");
        return;
      }
      if (result.code) { submitCode(result.code); return; }
      if (Math.max(image.naturalWidth, image.naturalHeight) <= limit) break;
    }
    throw new Error((window.uiText?.("QR-код не найден.") ?? "QR-код не найден."));
  } catch (error) {
    if (!job.cancelled && operation === job) {
      pendingPhoto = photo;
      retry.hidden = false;
      setFeedback((window.uiText?.("Не удалось распознать фото на устройстве. Выберите другой снимок или разрешите обработку на сервере.") ?? "Не удалось распознать фото на устройстве. Выберите другой снимок или разрешите обработку на сервере."), "error");
    }
  } finally {
    if (job.engine) job.engine.cancelled = true;
    dispose(job);
    if (operation === job) operation = null;
    syncControls();
  }
}

retry.addEventListener("click", async () => {
  if (!pendingPhoto || operation || submitted) return;
  const photo = pendingPhoto;
  const job = { controller: new AbortController() };
  operation = job;
  syncControls();
  setFeedback((window.uiText?.("Отправляем фото на сервер для распознавания…") ?? "Отправляем фото на сервер для распознавания…"));
  const timeout = setTimeout(() => job.controller.abort(), 60000);
  try {
    const data = new FormData();
    data.append("photo", photo, photo.name || "camera.jpg");
    const response = await fetch(reader.dataset.photoUrl, {
      method: "POST", body: data, signal: job.controller.signal,
      headers: { "X-CSRFToken": form.elements.csrfmiddlewaretoken.value },
    });
    if (response.redirected || response.status === 403) throw new Error((window.uiText?.("Обновите страницу и проверьте вход в аккаунт.") ?? "Обновите страницу и проверьте вход в аккаунт."));
    const result = await response.json();
    if (!response.ok || typeof result.code !== "string") throw new Error(result.error || (window.uiText?.("Сервер не смог обработать фото.") ?? "Сервер не смог обработать фото."));
    if (operation === job && !job.cancelled) submitCode(result.code);
  } catch (error) {
    if (!job.cancelled && operation === job) {
      setFeedback(error instanceof TypeError || error instanceof SyntaxError || error.name === "AbortError"
        ? (window.uiText?.("Не удалось получить ответ сервера. Проверьте связь и повторите.") ?? "Не удалось получить ответ сервера. Проверьте связь и повторите.")
        : error.message, "error");
    }
  } finally {
    clearTimeout(timeout);
    if (operation === job) operation = null;
    syncControls();
  }
});

function selectPhoto(buttonId, inputId) {
  const input = reader.querySelector(inputId);
  reader.querySelector(buttonId).addEventListener("click", () => {
    stopCamera();
    clearFallback();
    setFeedback("");
    input.value = "";
    input.click();
  });
  input.addEventListener("change", () => {
    const photo = input.files[0];
    input.value = "";
    if (photo) readPhoto(photo);
  });
}

selectPhoto("#choose-photo", "#photo-file");
start.addEventListener("click", () => { setMode("auto"); openCamera(); });
video.addEventListener("resize", () => { if (camera?.ready) showCameraInfo(camera); });
device.addEventListener("change", () => openCamera(device.value));
function closeCamera() {
  stopCamera();
  setFeedback((window.uiText?.("Камера выключена.") ?? "Камера выключена."));
}
reader.querySelector("#stop-camera").addEventListener("click", closeCamera);
preview.addEventListener("cancel", event => { event.preventDefault(); closeCamera(); });
capture.addEventListener("click", () => {
  const session = camera;
  if (!session?.ready || session.capturing || submitted || operation) return;
  const canvas = document.createElement("canvas");
  if (!drawFrame(video, canvas, 3200, true)) {
    setFeedback((window.uiText?.("Кадр ещё не готов. Попробуйте ещё раз.") ?? "Кадр ещё не готов. Попробуйте ещё раз."));
    return;
  }
  session.capturing = true;
  syncControls();
  setFeedback((window.uiText?.("Обрабатываем кадр…") ?? "Обрабатываем кадр…"));
  canvas.toBlob(blob => {
    if (camera !== session || submitted || document.hidden) return;
    if (blob) readPhoto(blob);
    else {
      session.capturing = false;
      syncControls();
      setFeedback((window.uiText?.("Не удалось сохранить кадр. Повторите съёмку.") ?? "Не удалось сохранить кадр. Повторите съёмку."));
    }
  }, "image/jpeg", 0.95);
});

reader.addEventListener("dragover", event => {
  if (event.dataTransfer.types.includes("Files")) event.preventDefault();
});
reader.addEventListener("drop", event => {
  const file = event.dataTransfer.files[0];
  if (!file) return;
  event.preventDefault();
  if (!operation && !submitted) readPhoto(file);
});
document.addEventListener("visibilitychange", () => {
  if (document.hidden && camera) {
    stopCamera();
    setFeedback((window.uiText?.("Камера выключена. Включите её снова для сканирования.") ?? "Камера выключена. Включите её снова для сканирования."));
  }
});
window.addEventListener("pagehide", () => {
  if (submitTimer !== null) { clearTimeout(submitTimer); submitTimer = null; }
  stopCamera();
  if (operation?.engine) operation.engine.cancelled = true;
  dispose(operation);
  operation = null;
  clearFallback();
});
window.addEventListener("pageshow", event => {
  if (event.persisted) {
    submitted = false;
    setFeedback("");
    syncControls();
  }
});
