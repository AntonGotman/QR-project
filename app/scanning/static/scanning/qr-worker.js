import { prepareZXingModule, readBarcodes } from "./vendor/zxing-wasm/reader/index.js";

prepareZXingModule({
    overrides: {
        locateFile: path => new URL(`./vendor/zxing-wasm/reader/${path}`, import.meta.url).href,
    },
});

self.addEventListener("message", async ({ data: { id, image } }) => {
    try {
        const results = await readBarcodes(image, { formats: ["QRCode"], tryHarder: true });
        const codes = results.map(({ text, position }) => ({
            text,
            corners: [position.topLeft, position.topRight, position.bottomRight, position.bottomLeft],
        }));
        self.postMessage({ id, codes });
    } catch (error) {
        self.postMessage({ id, error: String(error) });
    }
});
