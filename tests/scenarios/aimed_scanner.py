"""Exercise QR selection with real decoded frames in the Chromium viewfinder."""

import argparse
import base64
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image
from playwright.sync_api import expect, sync_playwright

from identify_drill import SCANNER, check_card, choose_file, log_in

LANDSCAPE = (960, 720)
PORTRAIT = (720, 960)
AIM_HINT = "Поместите QR-код целиком в рамку"
AMBIGUOUS = "Несколько QR-кодов в рамке. Приблизьтесь к нужной метке"
MULTI_PHOTO = "На фото несколько QR-кодов. Обрежьте фото или снимите метку заново."

# Canvas streams deliver one frame per paint. Inspect the real worker replies to tell when
# a particular frame was decoded, without relying on the duration of Chromium's polling.
CAMERA_SCRIPT = """
const sizes = { landscape: [960, 720], portrait: [720, 960] };
const devices = Object.keys(sizes).map(deviceId => ({
    kind: "videoinput", deviceId, label: deviceId
}));
let current;
let paintNumber = 0;
const reads = [];
navigator.mediaDevices.enumerateDevices = async () => devices;
navigator.mediaDevices.getUserMedia = async ({ video }) => {
    const deviceId = video.deviceId?.exact || "landscape";
    const canvas = document.createElement("canvas");
    [canvas.width, canvas.height] = sizes[deviceId];
    const context = canvas.getContext("2d", { alpha: false });
    context.fillStyle = "white";
    context.fillRect(0, 0, canvas.width, canvas.height);
    const stream = canvas.captureStream(0);
    const [track] = stream.getVideoTracks();
    const getSettings = track.getSettings.bind(track);
    track.getSettings = () => ({ ...getSettings(), deviceId });
    current = { context, track };
    return stream;
};
const BrowserWorker = window.Worker;
window.Worker = class extends BrowserWorker {
    constructor(url, options) {
        super(url, options);
        this.labels = new Map();
        this.addEventListener("message", ({data}) => {
            if (!this.labels.has(data.id)) return;
            reads.push({ marker: this.labels.get(data.id), codes: data.codes });
            this.labels.delete(data.id);
        });
    }
    postMessage(message, ...args) {
        if (message.image) this.labels.set(message.id, message.image.data[0]);
        return super.postMessage(message, ...args);
    }
};
window.aimTest = {
    reads,
    async show(encoded) {
        const image = new Image();
        image.src = "data:image/png;base64," + encoded;
        await image.decode();
        const marker = 20 + 24 * (paintNumber++ % 9);
        current.track.requestFrame();
        current.context.drawImage(image, 0, 0);
        current.context.fillStyle = "rgb(" + [marker, marker, marker].join(",") + ")";
        current.context.fillRect(0, 0, 24, 24);
        return marker;
    }
};
"""


def label_image(labels, name, side):
    with Image.open(labels / f"{name}.png") as image:
        return image.convert("RGB").resize((side, side), Image.Resampling.NEAREST)


def paste_label(frame, labels, name, side, center, *, crop=False):
    label = label_image(labels, name, side)
    left, top = center[0] - side // 2, center[1] - side // 2
    if crop:
        label = label.crop((side // 2, 0, side, side))
        left += side // 2
    frame.paste(label, (left, top))


def make_frame(labels, case, target="drill-1", size=LANDSCAPE):
    width, height = size
    center = (width // 2, height // 2)
    later = "drill-2" if target == "drill-1" else "drill-1"
    outside = (835, 360) if size == LANDSCAPE else (360, 835)
    frame = Image.new("RGB", size, "white")

    if case in ("aimed", "clipped", "unreadable"):
        paste_label(frame, labels, later, 210, outside)
    if case in ("aimed", "ambiguous", "crossing"):
        paste_label(frame, labels, target, 116, center)
    if case == "ambiguous":
        paste_label(frame, labels, later, 130, (637, 360))
    if case == "crossing":
        paste_label(frame, labels, later, 150, (720, 360))
    if case == "clipped":
        paste_label(frame, labels, target, 370, (355, 360))
    if case == "unreadable":
        paste_label(frame, labels, target, 156, center, crop=True)
    if case == "off-aim":
        paste_label(frame, labels, target, 126, (625, 360))
    return frame


def open_camera(page, photo):
    page.get_by_role("button", name="Включить камеру").click()
    dialog = page.get_by_role("dialog", name="Камера")
    if photo:
        dialog.get_by_role("button", name="Фото", exact=True).click()
    expect(dialog.get_by_role("button", name="Сделать снимок")).to_be_enabled()
    return dialog


def show_frame(page, frame, *, wait_for_display=True):
    png = BytesIO()
    frame.save(png, format="PNG")
    marker = page.evaluate("image => window.aimTest.show(image)", base64.b64encode(png.getvalue()).decode())
    if not wait_for_display:
        return marker
    page.wait_for_function("""marker => {
        const video = document.querySelector("#camera-dialog video");
        if (video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) return false;
        const canvas = document.createElement("canvas");
        canvas.width = canvas.height = 1;
        const context = canvas.getContext("2d");
        context.drawImage(video, 0, 0, 10, 10, 0, 0, 1, 1);
        return Math.abs(context.getImageData(0, 0, 1, 1).data[0] - marker) < 8;
    }""", arg=marker)
    return marker


def read_frame(page, dialog, frame, photo):
    first = page.evaluate("window.aimTest.reads.length")
    marker = show_frame(page, frame)
    if photo:
        dialog.get_by_role("button", name="Сделать снимок").click()
    result = page.wait_for_function("""({first, marker}) =>
        window.aimTest.reads.slice(first).find(read => Math.abs(read.marker - marker) < 8)
    """, arg={"first": first, "marker": marker})
    return result.json_value()["codes"]


def scanner_posts(page):
    requests = []

    def record(request):
        if request.method == "POST" and request.url.endswith("/scanner/"):
            requests.append(request)

    page.on("request", record)
    return requests


def check_aimed_camera(browser, url, labels, *, photo):
    page = browser.new_page()
    page.add_init_script(CAMERA_SCRIPT)
    log_in(page, url)
    posts = scanner_posts(page)
    dialog = open_camera(page, photo)
    check_frame_alignment(page, LANDSCAPE)

    for case, count, message in (
        ("ambiguous", 2, AMBIGUOUS),
        ("crossing", 2, AMBIGUOUS),
        ("clipped", 2, AIM_HINT),
        ("unreadable", 1, AIM_HINT),
        ("off-aim", 1, AIM_HINT),
    ):
        codes = read_frame(page, dialog, make_frame(labels, case), photo)
        assert len(codes) == count, (case, [code["text"] for code in codes])
        expect(dialog.get_by_role("status")).to_contain_text(message)
        expect(dialog).to_be_visible()
        expect(page).to_have_url(SCANNER)
        assert not posts, case

    for index, (target, number, place) in enumerate((
        ("drill-1", "00000001", "Стеллаж А"),
        ("drill-2", "00000002", "Стеллаж Б"),
    )):
        if index:
            page.get_by_role("link", name="Сканировать предмет").click()
            dialog = open_camera(page, photo)
        frame = make_frame(labels, "aimed", target)
        if not photo:
            codes = read_frame(page, dialog, frame, photo)
            assert len(codes) == 2
            assert len(posts) == index
        show_frame(page, frame, wait_for_display=photo)
        if photo:
            dialog.get_by_role("button", name="Сделать снимок").click()
        check_card(page, number, place)
        assert len(posts) == index + 1
    page.close()
    mode = "Photo" if photo else "Auto"
    print(f"{mode}: both targets beat a larger QR outside the frame; ambiguous, crossing, clipped, unreadable and off-aim cases stayed open.")


def check_frame_alignment(page, expected_source):
    frame = page.locator(".camera-frame")
    expect(frame).to_be_visible()
    page.wait_for_function("""size => {
        const video = document.querySelector("#camera-dialog video");
        const finder = video.getBoundingClientRect();
        const frame = document.querySelector(".camera-frame").getBoundingClientRect();
        if (video.videoWidth !== size[0] || video.videoHeight !== size[1]) return false;
        const expected = Math.min(...size) * (2 / 3) *
            Math.min(finder.width / size[0], finder.height / size[1]);
        return Math.abs(frame.width - expected) < 1 &&
            Math.abs(frame.height - expected) < 1 &&
            Math.abs(frame.left + frame.width / 2 - finder.left - finder.width / 2) < 1 &&
            Math.abs(frame.top + frame.height / 2 - finder.top - finder.height / 2) < 1;
    }""", arg=expected_source)


def check_confirmation_and_orientation(browser, url, labels):
    page = browser.new_page(viewport={"width": 400, "height": 850})
    page.add_init_script(CAMERA_SCRIPT)
    log_in(page, url)
    posts = scanner_posts(page)
    dialog = open_camera(page, photo=False)
    check_frame_alignment(page, LANDSCAPE)
    first = make_frame(labels, "aimed", "drill-1")
    second = make_frame(labels, "aimed", "drill-2")
    read_frame(page, dialog, first, photo=False)
    reads = page.evaluate("window.aimTest.reads.length")
    # Let several polling intervals elapse while the virtual camera holds the same frame.
    page.wait_for_timeout(400)
    assert page.evaluate("window.aimTest.reads.length") == reads
    assert not posts
    for frame in (
        make_frame(labels, "ambiguous"), first,
        make_frame(labels, "unreadable"), first, second, first,
    ):
        read_frame(page, dialog, frame, photo=False)
        assert not posts
    selector = dialog.get_by_role("combobox", name="Выбрать камеру")
    selector.select_option("portrait")
    check_frame_alignment(page, PORTRAIT)
    page.set_viewport_size({"width": 850, "height": 400})
    check_frame_alignment(page, PORTRAIT)
    target = make_frame(labels, "aimed", "drill-1", PORTRAIT)
    read_frame(page, dialog, target, photo=False)
    assert not posts
    show_frame(page, target, wait_for_display=False)
    check_card(page, "00000001", "Стеллаж А")
    assert len(posts) == 1
    page.close()
    print("Auto: two consecutive frames required; ambiguity, loss, different codes and lens switch reset confirmation. Frame alignment passed across rotation and stream sizes.")


def check_multiple_file(browser, url, labels):
    page = browser.new_page()
    log_in(page, url)
    posts = scanner_posts(page)
    with TemporaryDirectory() as directory:
        photo = Path(directory) / "two-qrs.png"
        make_frame(labels, "aimed").save(photo)
        choose_file(page, photo)
        expect(page.get_by_role("status")).to_have_text(MULTI_PHOTO)
        assert not posts
        page.get_by_role("button", name="Распознать фото на сервере").click()
        expect(page.get_by_role("alert")).to_have_text(MULTI_PHOTO)
        expect(page).to_have_url(SCANNER)
        assert len(posts) == 1
    choose_file(page, labels / "drill-1.png")
    check_card(page, "00000001", "Стеллаж А")
    page.close()
    print("File: two QR codes rejected locally and via explicit Django fallback; a single QR still opens its card.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8021")
    parser.add_argument("--labels", type=Path, default=Path(".demo-labels"))
    parser.add_argument("--chromium", help="Use an installed Chromium executable.")
    args = parser.parse_args()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        try:
            check_aimed_camera(browser, args.url, args.labels, photo=False)
            check_aimed_camera(browser, args.url, args.labels, photo=True)
            check_confirmation_and_orientation(browser, args.url, args.labels)
            check_multiple_file(browser, args.url, args.labels)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
