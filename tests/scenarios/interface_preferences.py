"""Exercise the device settings through the same controls that staff use."""

import re

from playwright.sync_api import expect

from identify_drill import choose_file


def check_preferences(page, url, labels):
    page.goto(f"{url}/profile/settings/")
    theme = page.get_by_role("button", name="Тема оформления")
    theme.click()
    expect(page.get_by_role("button", name="Системная", exact=True)).to_be_focused()
    page.keyboard.press("Escape")
    expect(theme).to_be_focused()
    theme.press("ArrowDown")
    page.keyboard.press("Home")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    page.reload()
    expect(theme).to_contain_text("Тёмная")
    theme.click()
    page.get_by_role("button", name="Системная", exact=True).click()
    for scheme in ("dark", "light"):
        page.emulate_media(color_scheme=scheme)
        expect(page.locator("html")).to_have_attribute("data-theme", scheme)

    page.get_by_role("link", name="Открыть документацию").click()
    expect(page.get_by_role("heading", name="Сотруднику")).to_be_visible()
    page.get_by_role("link", name="К общим настройкам").click()

    # Observe API calls across the real file decoder and the POST to Django.
    page.add_init_script("""
      const startTone = OscillatorNode.prototype.start;
      OscillatorNode.prototype.start = function (...args) {
        sessionStorage.tones = Number(sessionStorage.tones || 0) + 1;
        return startTone.apply(this, args);
      };
      navigator.vibrate = duration => {
        sessionStorage.vibrations = Number(sessionStorage.vibrations || 0) + 1;
        return true;
      };
    """)
    for feedback in (True, False):
        sound = page.get_by_role("switch", name="Звук сканера")
        vibration = page.get_by_role("switch", name="Вибрация сканера")
        hints = page.get_by_role("switch", name="Подсказки камеры")
        assert sound.is_checked() != feedback and vibration.is_checked() != feedback
        assert hints.is_checked() == feedback
        for label in ("Звук сканера", "Вибрация сканера", "Подсказки камеры"):
            page.get_by_text(label, exact=True).click()
        page.reload()
        assert sound.is_checked() == vibration.is_checked() == feedback
        assert hints.is_checked() != feedback
        if page.viewport_size["width"] < 821:
            page.get_by_role("button", name="Меню", exact=True).click()
        page.get_by_role("link", name="Сканер", exact=True).click()
        hint = page.locator("#scanner-hint")
        if feedback:
            expect(hint).to_be_hidden()
        else:
            expect(hint).to_be_visible()
        choose_file(page, labels / "no-qr.png")
        expect(page.get_by_role("status")).to_contain_text("Не удалось прочитать")
        before = page.evaluate("[Number(sessionStorage.tones || 0), Number(sessionStorage.vibrations || 0)]")
        choose_file(page, labels / "drill-1.png")
        expect(page).to_have_url(re.compile("/items/00000001/$"))
        after = page.evaluate("[Number(sessionStorage.tones || 0), Number(sessionStorage.vibrations || 0)]")
        assert after == [n + int(feedback) for n in before], (feedback, before, after)
        page.goto(f"{url}/profile/settings/")
