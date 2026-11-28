"""Read-only P0 mobile/locale regression on a running demo stand.

Use QR_TEST_A_LOGIN and QR_TEST_A_PASSWORD for an active demo administrator.
Optional QR_TEST_ORIGIN and PW_CHROMIUM_EXECUTABLE, as in check_transfer_browser.py.
Run with Playwright/Chromium installed. No inventory data is changed.
"""
import os

from playwright.sync_api import expect, sync_playwright


ORIGIN = os.environ.get("QR_TEST_ORIGIN", "http://localhost:8000").rstrip("/")


def geometry(page):
    return page.evaluate("""() => {
      const nav = document.getElementById('app-nav');
      const main = document.getElementById('main-content');
      const rect = node => {
        const r = node.getBoundingClientRect();
        return [r.x, r.y, r.width, r.height];
      };
      return {nav: rect(nav), main: rect(main), scroll: main.scrollTop,
              root: document.documentElement.scrollWidth,
              viewport: document.documentElement.clientWidth,
              windowScroll: window.scrollY};
    }""")


def stable(before, after):
    assert before["main"] == after["main"], (before, after)
    assert abs(before["scroll"] - after["scroll"]) <= 1, (before, after)
    assert after["root"] <= after["viewport"] + 1, after
    assert abs(before["windowScroll"] - after["windowScroll"]) <= 1, after


def contrast(page):
    pairs = page.evaluate("""() => {
      const style = getComputedStyle(document.documentElement);
      function luminance(token) {
        const value = style.getPropertyValue(token).trim();
        const channels = value.slice(1).match(/.{2}/g).map(v => parseInt(v, 16) / 255);
        return channels.map(v => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4)
          .reduce((sum, v, i) => sum + v * [.2126, .7152, .0722][i], 0);
      }
      return [['--ink','--surface'], ['--muted','--surface'],
              ['--brand','--surface'], ['--on-primary','--primary'],
              ['--danger','--danger-soft'], ['--success','--success-soft']]
        .map(([a,b]) => {const x=luminance(a), y=luminance(b);
          return [a,b,(Math.max(x,y)+.05)/(Math.min(x,y)+.05)];});
    }""")
    for a, b, ratio in pairs:
        assert ratio >= 4.5, (a, b, ratio)


def check_mobile(page, width, theme, scale):
    page.set_viewport_size({"width": width, "height": 568})
    page.evaluate("""([theme, scale]) => {
      localStorage.setItem('qr-ui-theme', theme);
      localStorage.setItem('qr-ui-scale', scale);
    }""", [theme, scale])
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-theme", theme)
    expect(page.locator("html")).to_have_attribute("data-ui-scale", scale)
    expect(page.locator("#menu-toggle")).to_be_visible()
    # Local DOM-only spacer guarantees a scrollable background even on an empty demo.
    page.evaluate("""() => {
      const main = document.getElementById('main-content');
      const spacer = document.createElement('div');
      spacer.style.height = '900px';
      spacer.setAttribute('aria-hidden','true');
      main.append(spacer);
      main.scrollTop = 120;
    }""")
    toggle = page.locator("#menu-toggle")
    nav = page.locator("#app-nav")
    before = geometry(page)
    assert before["scroll"] > 0
    toggle.click()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    page.wait_for_function("""() => {
      const nav = document.getElementById('app-nav');
      return Math.abs(nav.getBoundingClientRect().right -
                      document.documentElement.clientWidth) <= 1;
    }""")
    opened = geometry(page)
    stable(before, opened)
    assert page.locator("#main-content").evaluate("node => node.inert")
    assert nav.evaluate("node => node.scrollHeight > node.clientHeight"), "Use an administrator account with a long menu"
    box = nav.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.wheel(0, 2000)
    page.wait_for_function("document.getElementById('app-nav').scrollTop > 0")
    page.mouse.wheel(0, 2000)
    page.wait_for_function("""() => {
      const nav = document.getElementById('app-nav');
      return nav.scrollTop + nav.clientHeight >= nav.scrollHeight - 2;
    }""")
    bottom = geometry(page)
    stable(opened, bottom)
    assert opened["nav"] == bottom["nav"], (opened, bottom)
    page.mouse.wheel(0, -3000)
    page.wait_for_function("document.getElementById('app-nav').scrollTop <= 1")
    top = geometry(page)
    stable(opened, top)
    assert opened["nav"] == top["nav"], (opened, top)
    page.keyboard.press("Escape")
    expect(toggle).to_have_attribute("aria-expanded", "false")
    assert not page.locator("#main-content").evaluate("node => node.inert")
    stable(before, geometry(page))
    contrast(page)
    print(f"OK: {width}px {theme} {scale}")


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("PW_CHROMIUM_EXECUTABLE"))
        for locale, username, password, sign_in in (
            ("ru-RU", "Логин", "Пароль", "Войти"),
            ("en-US", "Username", "Password", "Sign in"),
        ):
            context = browser.new_context(locale=locale, viewport={"width":390,"height":568},
                                          is_mobile=True, has_touch=True)
            page = context.new_page()
            page.goto(ORIGIN + "/login/")
            page.get_by_label(username, exact=True).fill(os.environ["QR_TEST_A_LOGIN"])
            page.get_by_label(password, exact=True).fill(os.environ["QR_TEST_A_PASSWORD"])
            page.get_by_role("button", name=sign_in, exact=True).click()
            expect(page.locator("#menu-toggle")).to_be_visible()
            expect(page.locator("html")).to_have_attribute("lang", locale[:2])
            for width in (320, 360, 390, 430):
                for theme in ("light", "dark"):
                    for scale in ("normal", "large", "larger"):
                        check_mobile(page, width, theme, scale)
            context.close()
        browser.close()


if __name__ == "__main__":
    main()
