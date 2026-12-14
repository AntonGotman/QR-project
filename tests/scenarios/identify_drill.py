"""Run T01 and the desktop portion of T02 against the seeded local stand."""

import argparse
import re
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

SCANNER = re.compile(r"/scanner/$")
DRILLS = (
    ("drill-1", "00000001", "Стеллаж А"),
    ("drill-2", "00000002", "Стеллаж Б"),
)
CAMERA_TRACK = 'document.querySelector("#camera-dialog video").srcObject?.getVideoTracks()[0]'


def log_in(page, url, *, username="demo-employee", password="qrtrail-demo-only"):
    page.goto(f"{url}/scanner/")
    page.locator("[name=username]").fill(username)
    page.locator("[name=password]").fill(password)
    page.get_by_role("button", name="Войти").click()
    expect(page).to_have_url(SCANNER)
    expect(page.get_by_role("button", name="Включить камеру")).to_be_visible()
    expect(page.get_by_role("button", name="Выбрать файл")).to_be_visible()


def choose_file(page, photo):
    with page.expect_file_chooser() as picker:
        page.get_by_role("button", name="Выбрать файл").click()
    picker.value.set_files(photo)


def check_card(page, number, place):
    expect(page).to_have_url(re.compile(rf"/items/{number}/$"), timeout=12_000)
    expect(page.get_by_role("heading", name="Дрель")).to_be_visible()
    expect(page.get_by_text(number, exact=True)).to_be_visible()
    expect(page.locator("dl").get_by_text(place, exact=True)).to_be_visible()


def check_files(browser, url, labels):
    page = browser.new_page()
    log_in(page, url)
    expect(page.get_by_role("button", name="Распознать фото на сервере")).to_be_hidden()

    for label, number, place in (*DRILLS, ("drill-1-copy", "00000001", "Стеллаж А")):
        with page.expect_request(lambda request: request.method == "POST") as submitted:
            choose_file(page, labels / f"{label}.png")
        assert b"\x89PNG\r\n\x1a\n" not in submitted.value.post_data_buffer
        check_card(page, number, place)
        page.get_by_role("link", name="Сканировать предмет").click()

    for index in (1, 2):
        choose_file(page, labels / f"place-{index}.png")
        expect(page).to_have_url(re.compile(rf"/places/{index:08}/$"))
        page.get_by_role("link", name="Сканировать предмет").click()
    choose_file(page, labels / "foreign-drill-1.png")
    expect(page.get_by_role("alert")).to_contain_text("Метка другой установки.")
    expect(page).to_have_url(SCANNER)

    choose_file(page, labels / "no-qr.png")
    expect(page.get_by_role("status")).to_contain_text("Не удалось прочитать QR-код на устройстве.")
    page.get_by_role("button", name="Распознать фото на сервере").click()
    expect(page.get_by_role("alert")).to_contain_text("QR-код не найден.")
    choose_file(page, labels / "drill-2.png")
    check_card(page, "00000002", "Стеллаж Б")
    page.close()
    print("T01/T02: file picker, two cards, duplicate, place registers, foreign installation, unreadable photo and retry passed.")


def check_denied_camera(browser, url, labels):
    page = browser.new_page()
    log_in(page, url)
    cdp = page.context.new_cdp_session(page)
    context_id = cdp.send("Target.getTargetInfo")["targetInfo"]["browserContextId"]
    cdp.send(
        "Browser.setPermission",
        {
            "origin": url,
            "browserContextId": context_id,
            "permission": {"name": "camera"},
            "setting": "denied",
        },
    )
    page.get_by_role("button", name="Включить камеру").click()
    dialog = page.get_by_role("dialog", name="Сканировать предмет")
    expect(dialog).to_be_visible()
    expect(page.locator("dialog[open]")).to_have_count(1)
    expect(dialog.get_by_role("status")).to_contain_text(
        "Разрешите доступ в браузере или выберите файл."
    )
    choose_file(page, labels / "drill-1.png")
    check_card(page, "00000001", "Стеллаж А")
    page.close()
    print("T02: browser-denied camera permission and recovery via file passed.")


def check_camera_closed_during_permission(browser, url):
    for width, height in ((390, 844), (1366, 900)):
        page = browser.new_page(viewport={"width": width, "height": height})
        log_in(page, url)
        page.evaluate("""() => {
            const devices = navigator.mediaDevices;
            devices.getUserMedia = () => new Promise(resolve => {
                window.grantLatePermission = () => {
                    const canvas = document.createElement("canvas");
                    const stream = canvas.captureStream();
                    window.lateTrack = stream.getVideoTracks()[0];
                    resolve(stream);
                };
            });
            // Keep the document around to inspect a stream that arrives after the close.
            document.querySelector("#stop-camera").addEventListener("click", event => event.preventDefault());
        }""")
        dialog = page.get_by_role("dialog", name="Сканировать предмет")
        dialog.get_by_role("button", name="Включить камеру").click()
        expect(page.locator("dialog[open]")).to_have_count(1)
        expect(dialog.get_by_role("status")).to_have_text("Подключаем камеру…")
        dialog.get_by_role("link", name="Закрыть сканер").click()
        expect(page.locator("dialog[open]")).to_have_count(0)
        page.evaluate("window.grantLatePermission()")
        page.wait_for_function("window.lateTrack.readyState === 'ended'")
        assert page.locator("video").evaluate("video => video.srcObject === null")
        page.close()
    print("T02: one dialog and no video when permission resolves after close, at 390px and 1366px.")


@contextmanager
def camera_with_label(chromium, executable, photo, *, lead_in=False):
    with TemporaryDirectory() as directory:
        video = Path(directory) / "qr.y4m"
        filters = "scale=280:280:flags=neighbor,pad=640:480:-1:-1:white,format=yuv420p"
        if lead_in:
            filters += ",tpad=start_duration=4:color=white"
        subprocess.run(
            [
                "ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(photo),
                "-vf", filters, "-r", "10", "-t", "9" if lead_in else "2", str(video),
            ],
            check=True,
        )
        browser = chromium.launch(
            executable_path=executable,
            args=[
                "--use-fake-device-for-media-stream",
                "--use-fake-ui-for-media-stream",
                f"--use-file-for-fake-video-capture={video}",
            ],
        )
        try:
            yield browser
        finally:
            browser.close()


def check_automatic_camera(chromium, executable, url, labels):
    for label, number, place in DRILLS:
        with camera_with_label(chromium, executable, labels / f"{label}.png") as browser:
            page = browser.new_page()
            log_in(page, url)
            page.get_by_role("button", name="Включить камеру").click()
            check_card(page, number, place)
    with camera_with_label(chromium, executable, labels / "place-1.png") as browser:
        page = browser.new_page()
        log_in(page, url)
        page.get_by_role("button", name="Включить камеру").click()
        expect(page).to_have_url(re.compile(r"/places/00000001/$"))
    print("T01/T02: automatic camera opened both drill cards and the place register.")


def wait_for_visible_label(page):
    # The virtual camera shows a white frame first, so Photo can be selected before a QR appears.
    page.wait_for_function("""() => {
        const video = document.querySelector("#camera-dialog video");
        if (!video.videoWidth || video.currentTime < 4.5) return false;
        const canvas = document.createElement("canvas");
        canvas.width = canvas.height = 32;
        const context = canvas.getContext("2d");
        context.drawImage(video, 0, 0, 32, 32);
        return context.getImageData(0, 0, 32, 32).data.some(
            (value, index) => index % 4 === 0 && value < 100
        );
    }""", timeout=12_000)


def check_manual_camera(chromium, executable, url, labels):
    cases = (
        *DRILLS,
        ("foreign-drill-1", None, "Метка другой установки."),
    )
    for label, number, expected in cases:
        with camera_with_label(chromium, executable, labels / f"{label}.png", lead_in=True) as browser:
            page = browser.new_page()
            log_in(page, url)
            page.get_by_role("button", name="Включить камеру").click()
            dialog = page.get_by_role("dialog", name="Сканировать предмет")
            photo = dialog.get_by_role("button", name="Фото", exact=True)
            photo.click()
            expect(photo).to_have_attribute("aria-pressed", "true")
            shutter = dialog.get_by_role("button", name="Сделать снимок")
            expect(shutter).to_be_enabled()
            expect(dialog.locator("#camera-device-button")).to_be_hidden()
            if label == "drill-1":
                shutter.click()
                expect(dialog.get_by_role("status")).to_contain_text("QR не считался.")
            wait_for_visible_label(page)
            expect(page).to_have_url(SCANNER)
            shutter.click()
            if number:
                check_card(page, number, expected)
            else:
                expect(page.get_by_role("alert")).to_contain_text(expected)
                expect(page).to_have_url(SCANNER)
    print("T01/T02: Photo waited for the shutter, retried a blank frame and checked the label on the server.")


def check_lens_selection(chromium, executable, url):
    browser = chromium.launch(
        executable_path=executable,
        args=["--use-fake-device-for-media-stream=device-count=2", "--use-fake-ui-for-media-stream"],
    )
    try:
        page = browser.new_page()
        log_in(page, url)
        start = page.get_by_role("button", name="Включить камеру")
        start.click()
        dialog = page.get_by_role("dialog", name="Сканировать предмет")
        selector = dialog.locator("#camera-device")
        trigger = dialog.locator("#camera-device-button")
        panel = dialog.locator("#camera-device-choices")
        expect(selector).to_be_hidden()
        expect(trigger).to_be_enabled()
        trigger.click()
        expect(panel.get_by_role("button")).to_have_count(2)
        page.keyboard.press("Escape")
        expect(panel).to_be_hidden()
        expect(dialog).to_be_visible()
        first_track = page.evaluate_handle(CAMERA_TRACK)
        first_id = first_track.evaluate("track => track.getSettings().deviceId")
        expect(selector).to_have_value(first_id)
        second_id = selector.evaluate("select => Array.from(select.options).find(o => !o.selected).value")
        photo = dialog.get_by_role("button", name="Фото", exact=True)
        photo.click()
        trigger.click()
        panel.locator('button[aria-pressed="false"]').click()
        expect(panel).to_be_hidden()
        page.wait_for_function(f"id => {CAMERA_TRACK}?.getSettings().deviceId === id", arg=second_id)
        expect(trigger).to_be_enabled()
        expect(selector).to_have_value(second_id)
        expect(photo).to_have_attribute("aria-pressed", "true")
        assert first_track.evaluate("track => track.readyState") == "ended"

        dialog.get_by_role("link", name="Закрыть сканер").click()
        expect(dialog).to_be_hidden()
        page.goto(f"{url}/scanner/")
        start.click()
        expect(selector).to_have_value(second_id)
        expect(dialog.get_by_role("button", name="Авто")).to_have_attribute("aria-pressed", "true")
        assert page.evaluate(f"{CAMERA_TRACK}.getSettings().deviceId") == second_id
        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
    finally:
        browser.close()
    print("T02: two cameras were listed, the selected stream switched, stopped and was restored on reopening.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8030")
    parser.add_argument("--labels", type=Path, default=Path(".demo-labels"))
    parser.add_argument("--chromium", help="Use an installed Chromium executable.")
    args = parser.parse_args()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=args.chromium, args=["--use-fake-device-for-media-stream"]
        )
        check_files(browser, args.url, args.labels)
        check_denied_camera(browser, args.url, args.labels)
        check_camera_closed_during_permission(browser, args.url)
        browser.close()
        check_automatic_camera(playwright.chromium, args.chromium, args.url, args.labels)
        check_manual_camera(playwright.chromium, args.chromium, args.url, args.labels)
        check_lens_selection(playwright.chromium, args.chromium, args.url)


if __name__ == "__main__":
    main()
