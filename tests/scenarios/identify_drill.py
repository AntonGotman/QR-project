"""Run T01 and the desktop portion of T02 against the seeded local stand."""

import argparse
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

SCANNER = re.compile(r"/scanner/$")
DRILLS = (
    ("drill-1", "00000001", "Стеллаж А"),
    ("drill-2", "00000002", "Стеллаж Б"),
)


def log_in(page, url):
    page.goto(url)
    page.locator("[name=username]").fill("demo-employee")
    page.locator("[name=password]").fill("qrtrail-demo-only")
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
    expect(page.get_by_text(place, exact=True)).to_be_visible()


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

    for label, message in (
        ("place-1", "Это метка места."),
        ("place-2", "Это метка места."),
        ("foreign-drill-1", "Метка другой установки."),
    ):
        choose_file(page, labels / f"{label}.png")
        expect(page.get_by_role("alert")).to_contain_text(message)
        expect(page).to_have_url(SCANNER)

    choose_file(page, labels / "no-qr.png")
    expect(page.get_by_role("status")).to_contain_text("Не удалось прочитать QR-код на устройстве.")
    page.get_by_role("button", name="Распознать фото на сервере").click()
    expect(page.get_by_role("alert")).to_contain_text("QR-код не найден.")
    choose_file(page, labels / "drill-2.png")
    check_card(page, "00000002", "Стеллаж Б")
    page.close()
    print("T01/T02: file picker, two cards, duplicate, wrong type/installation, unreadable photo and retry passed.")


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
    expect(page.get_by_role("dialog", name="Камера")).to_be_hidden()
    expect(page.get_by_role("status")).to_contain_text(
        "Разрешите доступ в браузере или выберите файл."
    )
    choose_file(page, labels / "drill-1.png")
    check_card(page, "00000001", "Стеллаж А")
    page.close()
    print("T02: browser-denied camera permission and recovery via file passed.")


def check_camera(chromium, executable, url, labels):
    with TemporaryDirectory() as directory:
        video = Path(directory) / "qr.y4m"
        for label, number, place in DRILLS:
            subprocess.run(
                [
                    "ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(labels / f"{label}.png"),
                    "-vf", "scale=280:280:flags=neighbor,pad=640:480:-1:-1:white,format=yuv420p",
                    "-r", "15", "-t", "2", str(video),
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
            page = browser.new_page()
            log_in(page, url)
            page.get_by_role("button", name="Включить камеру").click()
            check_card(page, number, place)
            browser.close()
    print("T01/T02: both drill labels opened the matching cards through the Chromium camera API.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8021")
    parser.add_argument("--labels", type=Path, default=Path(".demo-labels"))
    parser.add_argument("--chromium", help="Use an installed Chromium executable.")
    args = parser.parse_args()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=args.chromium, args=["--use-fake-device-for-media-stream"]
        )
        check_files(browser, args.url, args.labels)
        check_denied_camera(browser, args.url, args.labels)
        browser.close()
        check_camera(playwright.chromium, args.chromium, args.url, args.labels)


if __name__ == "__main__":
    main()
