"""Exercise QR selection with real decoded frames in the Chromium viewfinder."""

import argparse
import base64
import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image
from playwright.sync_api import expect, sync_playwright

from identify_drill import SCANNER, check_card, choose_file, log_in

LANDSCAPE = (960, 720)
PORTRAIT = (720, 960)
AIM_HINT = "Поместите QR-код целиком в рамку"
PHOTO_HINT = "QR не считался. Поместите метку целиком в рамку."
AMBIGUOUS = "Несколько QR в рамке. Приблизьтесь."
MULTI_PHOTO = "На фото несколько QR-кодов. Обрежьте фото или снимите метку заново."
READ_MESSAGE = "qrtrail-test-read:"

# Canvas streams deliver one frame per paint. Inspect the real worker replies to tell when
# a particular frame was decoded, without relying on the duration of Chromium's polling.
CAMERA_SCRIPT = """
const sizes = { zoom: [720, 960], main: [960, 720], front: [960, 720] };
let labels = { zoom: "Camera 4, Facing back", main: "Camera 0, Facing back", front: "Camera 0, Facing front" };
let current;
let paintNumber = 0;
let permissionGranted = false;
const opened = [];
const reads = [];
const torchChanges = [];
let failTorch = false;
navigator.mediaDevices.enumerateDevices = async () => Object.entries(labels).map(([deviceId, label]) => ({
    kind: "videoinput", deviceId, label: permissionGranted ? label : ""
}));
navigator.mediaDevices.getUserMedia = async ({ video }) => {
    permissionGranted = true;
    const deviceId = video.deviceId?.exact || "zoom";
    opened.push(deviceId);
    if (!sizes[deviceId]) throw new DOMException("Missing device", "NotFoundError");
    if (current && current.track.readyState !== "ended") throw new DOMException("Camera busy", "NotReadableError");
    const canvas = document.createElement("canvas");
    [canvas.width, canvas.height] = sizes[deviceId];
    const context = canvas.getContext("2d", { alpha: false });
    context.fillStyle = "white";
    context.fillRect(0, 0, canvas.width, canvas.height);
    const stream = canvas.captureStream(0);
    const [track] = stream.getVideoTracks();
    const getSettings = track.getSettings.bind(track);
    track.getSettings = () => ({ ...getSettings(), deviceId });
    track.getCapabilities = () => ({ torch: deviceId === "main" });
    track.applyConstraints = async ({ advanced: [{ torch }] }) => {
        if (failTorch) throw new DOMException("Torch unavailable", "NotReadableError");
        torchChanges.push({ deviceId, torch });
    };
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
            const read = { ...this.labels.get(data.id), codes: data.codes };
            reads.push(read);
            console.debug("qrtrail-test-read:" + JSON.stringify(read));
            this.labels.delete(data.id);
        });
    }
    postMessage(message, ...args) {
        if (message.image) {
            const { width, height, data } = message.image;
            this.labels.set(message.id, { marker: data[0], width, height });
        }
        return super.postMessage(message, ...args);
    }
};
window.aimTest = {
    reads,
    opened,
    torchChanges,
    rejectTorch() { failTorch = true; },
    setLabels(value) { labels = value; },
    async show(encoded) {
        const image = new Image();
        image.src = "data:image/png;base64," + encoded;
        await image.decode();
        const marker = 20 + 24 * (paintNumber++ % 9);
        current.track.requestFrame();
        current.context.drawImage(image, 0, 0);
        current.context.fillStyle = "rgb(" + [marker, marker, marker].join(",") + ")";
        const side = Math.min(image.width, image.height);
        current.context.fillRect((image.width - side) / 2, (image.height - side) / 2, 24, 24);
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
    outside = (780, 360) if size == LANDSCAPE else (360, 780)
    frame = Image.new("RGB", size, "white")

    if case in ("aimed", "unreadable"):
        paste_label(frame, labels, later, 138, outside)
    if case in ("aimed", "ambiguous", "crossing"):
        paste_label(frame, labels, target, 116, center)
    if case == "ambiguous":
        paste_label(frame, labels, later, 130, (center[0] + 157, center[1]))
    if case == "crossing":
        paste_label(frame, labels, later, 142, (center[0] + 292, center[1]))
    if case == "clipped":
        paste_label(frame, labels, target, 370, (center[0] - 125, center[1]))
    if case == "unreadable":
        paste_label(frame, labels, target, 156, center, crop=True)
    if case == "off-aim":
        paste_label(frame, labels, target, 126, (center[0] + 145, center[1]))
    return frame


def open_camera(page, photo):
    page.get_by_role("button", name="Включить камеру").click()
    dialog = page.get_by_role("dialog", name="Сканировать предмет")
    if photo:
        dialog.get_by_role("button", name="Фото", exact=True).click()
        expect(dialog.get_by_role("button", name="Сделать снимок")).to_be_enabled()
    else:
        expect(dialog.locator(".camera-frame")).to_be_visible()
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
        const side = Math.min(video.videoWidth, video.videoHeight);
        const x = (video.videoWidth - side) / 2;
        const y = (video.videoHeight - side) / 2;
        context.drawImage(video, x, y, 10, 10, 0, 0, 1, 1);
        return Math.abs(context.getImageData(0, 0, 1, 1).data[0] - marker) < 8;
    }""", arg=marker)
    return marker


def read_frame(page, dialog, frame, photo):
    first = page.evaluate("window.aimTest.reads.length")
    marker = show_frame(page, frame)
    if photo:
        # The next document can load before the worker reply can be queried in the old one.
        with page.expect_console_message(lambda message: message.text.startswith(READ_MESSAGE)) as reading:
            dialog.get_by_role("button", name="Сделать снимок").click()
        decoded = json.loads(reading.value.text.removeprefix(READ_MESSAGE))
        assert abs(decoded["marker"] - marker) < 8, decoded
    else:
        result = page.wait_for_function("""({first, marker}) =>
            window.aimTest.reads.slice(first).find(read => Math.abs(read.marker - marker) < 8)
        """, arg={"first": first, "marker": marker})
        decoded = result.json_value()
    assert decoded["width"] == decoded["height"] == min(frame.size), decoded
    return decoded["codes"]


def scanner_posts(page):
    requests = []

    def record(request):
        if request.method == "POST" and request.url.endswith("/scanner/"):
            requests.append(request)

    page.on("request", record)
    return requests


def check_whole_labels(codes, crop_side, expected):
    inset = crop_side / 6
    whole = [
        code for code in codes
        if all(inset <= point[axis] <= crop_side - inset for point in code["corners"] for axis in ("x", "y"))
    ]
    assert len(whole) == expected, codes


def check_aimed_camera(browser, url, labels, *, photo):
    page = browser.new_page(viewport={"width": 400, "height": 850})
    page.add_init_script(CAMERA_SCRIPT)
    log_in(page, url)
    posts = scanner_posts(page)
    dialog = open_camera(page, photo)
    check_frame_alignment(page, LANDSCAPE)

    for case, count, message in (
        ("ambiguous", 2, AMBIGUOUS),
        ("clipped", 1, PHOTO_HINT if photo else AIM_HINT),
        ("unreadable", 1, PHOTO_HINT if photo else AIM_HINT),
        ("off-aim", 1, PHOTO_HINT if photo else AIM_HINT),
    ):
        codes = read_frame(page, dialog, make_frame(labels, case), photo)
        assert len(codes) == count, (case, [code["text"] for code in codes])
        if case in ("ambiguous", "clipped"):
            check_whole_labels(codes, min(LANDSCAPE), 2 if case == "ambiguous" else 0)
        expect(dialog.get_by_role("status")).to_contain_text(message)
        expect(dialog).to_be_visible()
        expect(page).to_have_url(SCANNER)
        assert not posts, case

    for index, (case, target, number, place) in enumerate((
        ("aimed", "drill-1", "00000001", "Стеллаж А"),
        ("aimed", "drill-2", "00000002", "Стеллаж Б"),
        ("crossing", "drill-1", "00000001", "Стеллаж А"),
    )):
        if index:
            page.get_by_role("link", name="Сканировать предмет").click()
            dialog = open_camera(page, photo)
        size = LANDSCAPE
        if case == "crossing":
            page.set_viewport_size({"width": 850, "height": 400})
            check_frame_alignment(page, LANDSCAPE)
            dialog.get_by_role("combobox").select_option("zoom")
            size = PORTRAIT
            check_frame_alignment(page, size)
        frame = make_frame(labels, case, target, size)
        codes = read_frame(page, dialog, frame, photo)
        assert len(codes) == 2
        check_whole_labels(codes, min(size), 1)
        if case == "crossing":
            right = min(size) * (5 / 6)
            assert any(
                min(point["x"] for point in code["corners"]) < right <
                max(point["x"] for point in code["corners"]) for code in codes
            ), codes
        if not photo:
            assert len(posts) == index
            show_frame(page, frame, wait_for_display=False)
        check_card(page, number, place)
        assert len(posts) == index + 1
    page.close()
    mode = "Photo" if photo else "Auto"
    print(f"{mode}: both targets beat a larger QR outside the frame; one whole QR next to a partial QR opened its card; two whole, clipped-only, unreadable and off-aim cases stayed open.")


def check_frame_alignment(page, expected_source):
    frame = page.locator(".camera-frame")
    expect(frame).to_be_visible()
    page.wait_for_function("""size => {
        const video = document.querySelector("#camera-dialog video");
        const finder = document.querySelector(".camera-viewfinder").getBoundingClientRect();
        const image = video.getBoundingClientRect();
        const style = getComputedStyle(video);
        const frame = document.querySelector(".camera-frame").getBoundingClientRect();
        if (video.videoWidth !== size[0] || video.videoHeight !== size[1]) return false;
        const expected = finder.width * (2 / 3);
        return Math.abs(finder.width - finder.height) < 1 &&
            image.width === finder.width && image.height === finder.height &&
            style.objectFit === "cover" && style.objectPosition === "50% 50%" &&
            Math.abs(frame.width - expected) < 1 &&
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
    selector.select_option("zoom")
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


def check_default_lens(browser, url):
    page = browser.new_page()
    page.add_init_script(CAMERA_SCRIPT)
    log_in(page, url)
    dialog = open_camera(page, photo=False)
    selector = dialog.get_by_role("combobox", name="Выбрать камеру")
    expect(selector).to_have_value("main")
    assert page.evaluate("window.aimTest.opened") == ["zoom", "main"]
    assert page.evaluate("localStorage.getItem('qrtrail-preferred-camera')") is None
    selector.select_option("zoom")
    check_frame_alignment(page, PORTRAIT)
    page.reload()
    dialog = open_camera(page, photo=False)
    expect(dialog.get_by_role("combobox")).to_have_value("zoom")
    assert page.evaluate("window.aimTest.opened") == ["zoom"]
    page.close()

    for labels, expected in (
        ({"zoom": "Rear Telephoto", "front": "Camera 0", "main": "Camera 0"}, "zoom"),
        ({"zoom": "Rear Telephoto", "front": "Front Camera 0", "main": "Primary Back Camera"}, "main"),
        ({"front": "camera2 0, facing front", "zoom": "camera2 4, facing back", "main": "camera2 0, facing back"}, "main"),
    ):
        page = browser.new_page()
        page.add_init_script(CAMERA_SCRIPT)
        log_in(page, url)
        page.evaluate("labels => window.aimTest.setLabels(labels)", labels)
        dialog = open_camera(page, photo=False)
        expect(dialog.get_by_role("combobox")).to_have_value(expected)
        page.close()
    print("Lens: default Camera 0 chosen over Camera 4 and front Camera 0; explicit choice survived reload; primary rear and browser fallbacks passed.")


def check_viewfinder_controls(browser, url, labels):
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True)
    page.add_init_script(CAMERA_SCRIPT)
    log_in(page, url)
    dialog = open_camera(page, photo=False)
    shutter = dialog.get_by_role("button", name="Сделать снимок")
    expect(shutter).to_be_hidden()
    status = dialog.locator("#camera-status")
    expect(status).to_contain_text(AIM_HINT)
    auto_tools = dialog.locator(".camera-tools").bounding_box()
    read_frame(page, dialog, make_frame(labels, "ambiguous"), photo=False)
    expect(status).to_have_text(AMBIGUOUS)
    assert dialog.locator(".camera-tools").bounding_box() == auto_tools
    dialog.get_by_role("button", name="Фото", exact=True).click()
    expect(shutter).to_be_visible()
    expect(status).to_be_empty()

    finder = dialog.locator(".camera-viewfinder").bounding_box()
    frame = dialog.locator(".camera-frame").bounding_box()
    modes = dialog.get_by_role("group", name="Режим съёмки").bounding_box()
    tools = dialog.locator(".camera-tools").bounding_box()
    shot = shutter.bounding_box()
    assert modes["y"] + modes["height"] <= finder["y"]
    assert finder["y"] + finder["height"] < tools["y"]
    assert tools["y"] + tools["height"] < shot["y"]

    read_frame(page, dialog, Image.new("RGB", LANDSCAPE, "white"), photo=True)
    expect(status).to_have_text(PHOTO_HINT)
    notice = status.bounding_box()
    assert finder["y"] <= notice["y"] and notice["y"] + notice["height"] <= frame["y"]
    assert dialog.locator(".camera-tools").bounding_box() == tools
    assert shutter.bounding_box() == shot

    torch = dialog.get_by_role("button", name="Фонарик")
    expect(torch).to_be_enabled()
    torch.click()
    expect(torch).to_have_attribute("aria-pressed", "true")
    torch.click()
    expect(torch).to_have_attribute("aria-pressed", "false")
    assert page.evaluate("window.aimTest.torchChanges") == [
        {"deviceId": "main", "torch": True},
        {"deviceId": "main", "torch": False},
    ]
    page.evaluate("window.aimTest.rejectTorch()")
    torch.click()
    expect(dialog.get_by_text("Не удалось переключить фонарик.")).to_be_visible()
    expect(torch).to_have_attribute("aria-pressed", "false")
    assert shutter.bounding_box() == shot

    selector = dialog.get_by_role("combobox", name="Выбрать камеру")
    selector.select_option("zoom")
    check_frame_alignment(page, PORTRAIT)
    expect(torch).to_be_disabled()
    expect(dialog.get_by_text("Не удалось переключить фонарик.")).to_be_hidden()
    page.set_viewport_size({"width": 844, "height": 390})
    check_frame_alignment(page, PORTRAIT)
    expect(shutter).to_be_in_viewport()
    read_frame(page, dialog, Image.new("RGB", PORTRAIT, "white"), photo=True)
    expect(status).to_have_text(PHOTO_HINT)
    frame = dialog.locator(".camera-frame").bounding_box()
    notice = status.bounding_box()
    assert notice["y"] + notice["height"] <= frame["y"]
    track = page.evaluate_handle("document.querySelector('video').srcObject.getVideoTracks()[0]")
    with page.expect_file_chooser() as picker:
        dialog.get_by_role("button", name="Выбрать файл").click()
    expect(dialog).to_be_visible()
    expect(dialog.get_by_role("button", name="Включить камеру")).to_be_visible()
    assert track.evaluate("track => track.readyState") == "ended"
    picker.value.set_files(labels / "drill-1.png")
    check_card(page, "00000001", "Стеллаж А")
    page.close()
    print("Viewfinder: status overlay, stable buttons, torch and file picker passed in portrait and landscape.")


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
    parser.add_argument("--url", default="http://127.0.0.1:8030")
    parser.add_argument("--labels", type=Path, default=Path(".demo-labels"))
    parser.add_argument("--chromium", help="Use an installed Chromium executable.")
    args = parser.parse_args()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        try:
            check_aimed_camera(browser, args.url, args.labels, photo=False)
            check_aimed_camera(browser, args.url, args.labels, photo=True)
            check_confirmation_and_orientation(browser, args.url, args.labels)
            check_default_lens(browser, args.url)
            check_viewfinder_controls(browser, args.url, args.labels)
            check_multiple_file(browser, args.url, args.labels)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
