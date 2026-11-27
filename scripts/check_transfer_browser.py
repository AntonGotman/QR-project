"""Exercise group handoff and real lease expiry with two browser sessions on a demo stand."""

import base64
import os

from playwright.sync_api import expect, sync_playwright

origin = os.environ.get("QR_TEST_ORIGIN", "http://localhost:8000").rstrip("/")
camera = """navigator.mediaDevices.getUserMedia = async () => {
  const image = new Image();
  const canvas = document.createElement('canvas');
  canvas.width = 640;
  canvas.height = 480;
  const ctx = canvas.getContext('2d');
  function paint() {
    const source = sessionStorage.getItem('test-qr');
    if (source && source !== image.src) image.src = source;
    ctx.fillStyle = 'white';
    ctx.fillRect(0, 0, 640, 480);
    if (source && image.complete && image.naturalWidth) {
      ctx.drawImage(image, 8, 16, 180, 180);
      canvas.dataset.painted = source;
    }
  }
  paint();
  const timer = setInterval(paint, 100);
  window.addEventListener('pagehide', () => clearInterval(timer));
  return canvas.captureStream(12);
}"""


def login(browser, side):
    page = browser.new_page()
    page.add_init_script(camera)
    page.goto(origin + "/login/")
    page.get_by_label("Логин").fill(os.environ["QR_TEST_" + side + "_LOGIN"])
    page.get_by_label("Пароль").fill(os.environ["QR_TEST_" + side + "_PASSWORD"])
    page.get_by_role("button", name="Войти").click()
    qr = page.get_by_alt_text("Персональный QR", exact=False).screenshot()
    return page, qr


def scan(page, picture, mode):
    if mode == "file":
        with page.expect_file_chooser() as chooser:
            page.get_by_role("button", name="Выбрать фото").click()
        chooser.value.set_files({"name": "label.png", "mimeType": "image/png", "buffer": picture})
        return
    if mode == "frame":
        # A shutter press must also work if the browser decoder cannot load.
        page.route("**/vendor/qr-scanner/**", lambda route: route.abort())
    page.evaluate("sessionStorage.removeItem('test-qr')")
    page.get_by_role("button", name="Включить камеру").click()
    video = page.locator("#camera")
    expect(video).to_be_visible()
    expect(video).to_have_css("opacity", "1")
    page.wait_for_function("video => video.videoWidth > 0 && !video.paused", arg=video.element_handle())
    source = "data:image/png;base64," + base64.b64encode(picture).decode()
    page.evaluate("v => sessionStorage.setItem('test-qr', v)", source)
    if mode == "frame":
        page.wait_for_function("""() => {
          const track = document.querySelector('#camera').srcObject.getVideoTracks()[0];
          return track.canvas.dataset.painted === sessionStorage.getItem('test-qr');
        }""")
        page.evaluate("""() => new Promise(resolve => document.querySelector('#camera')
          .requestVideoFrameCallback(() => resolve()))""")
        page.get_by_role("button", name="Снять кадр").click()


def start(sender, recipient_qr, mode):
    sender.goto(origin + "/transfers/new/")
    choice = sender.get_by_role("checkbox").first
    choice.check()
    identifier = choice.input_value()
    sender.get_by_role("button", name="Выбрать получателя").click()
    scan(sender, recipient_qr, mode)
    expect(sender.get_by_role("button", name="Отменить передачу")).to_be_visible()
    return sender.url.split("?")[0], identifier


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("PW_CHROMIUM_EXECUTABLE")
        )
        sender, sender_qr = login(browser, "A")
        recipient, recipient_qr = login(browser, "B")
        page, item = start(sender, recipient_qr, "auto")
        recipient.goto(page)
        sender.context.set_offline(True)
        expect(recipient.locator(".state")).to_have_text("Отменена", timeout=35000)
        sender.context.set_offline(False)
        sender.reload()
        expect(sender.locator(".state")).to_have_text("Отменена")
        page, second_item = start(sender, recipient_qr, "file")
        assert item == second_item
        recipient.goto(page)
        scan(recipient, sender_qr, "frame")
        for tab in (recipient, sender):
            expect(tab.locator(".state")).to_have_text("Завершена", timeout=11000)
        recipient.goto(origin + "/my-items/")
        expect(recipient.locator(f'main a[href="/items/{item}/"]')).to_be_visible()
        sender.goto(origin + "/my-items/")
        expect(sender.locator(f'main a[href="/items/{item}/"]')).to_have_count(0)
        browser.close()
    print(
        "Передача отменена после потери связи. Вторая передача завершена у обоих участников."
    )


if __name__ == "__main__":
    main()
