let worker;
let nextId = 0;
const pending = new Map();

function decoderWorker() {
    if (worker) return worker;

    const decoder = new Worker(new URL("./qr-worker.js", import.meta.url), { type: "module" });
    decoder.addEventListener("message", ({ data: { id, codes, error } }) => {
        const request = pending.get(id);
        if (!request) return;

        pending.delete(id);
        if (error) request.reject(new Error(error));
        else request.resolve(codes);
    });
    decoder.addEventListener("error", () => {
        decoder.terminate();
        worker = null;
        for (const request of pending.values()) {
            request.reject(new Error("QR decoder unavailable"));
        }
        pending.clear();
    });
    worker = decoder;
    return worker;
}

export function readQrCodes(image) {
    return new Promise((resolve, reject) => {
        const decoder = decoderWorker();
        const id = nextId++;
        pending.set(id, { resolve, reject });
        try {
            decoder.postMessage({ id, image }, [image.data.buffer]);
        } catch (error) {
            pending.delete(id);
            reject(error);
        }
    });
}
