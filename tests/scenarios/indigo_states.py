"""Capture a clean demo installation with an administrator and seed_demo --legacy data."""

import argparse
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def capture(page, output, theme, baseline):
    page.set_default_timeout(4000)
    page.goto("/login/")
    if not baseline:
        expect(page.locator("html")).to_have_attribute("data-theme", "light")
        page.goto("/register/")
        expect(page.locator("html")).to_have_attribute("data-theme", "light")
        page.locator('[name="username"]').click()
        expect(page.locator('[name="username"]')).not_to_have_css("box-shadow", "none")
        page.goto("/login/")
    page.evaluate("value => localStorage.setItem('qrtrail-theme', value)", theme)
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-theme", theme)

    def shot(name, control):
        page.wait_for_timeout(210)
        rect = control.bounding_box()
        clip = {
            "x": max(0, rect["x"] - 12),
            "y": rect["y"] - 12 + page.evaluate("scrollY"),
            "width": rect["width"] + 24,
            "height": rect["height"] + 24,
        }
        page.screenshot(path=output / f"{name}.png", clip=clip)
        return control.evaluate("el => getComputedStyle(el).backgroundColor")

    def focus_field(control):
        control.scroll_into_view_if_needed()
        before = control.bounding_box()
        control.click()
        assert before == control.bounding_box()
        if not baseline:
            expect(control).not_to_have_css("box-shadow", "none")

    username = page.locator('[name="username"]')
    focus_field(username)
    shot("login", username)
    username.fill(os.environ["QRTRAIL_REVIEW_USER"])
    page.keyboard.press("Tab")
    password = page.locator('[name="password"]')
    expect(password).to_be_focused()
    if not baseline:
        expect(password).not_to_have_css("box-shadow", "none")
    password.fill(os.environ["QRTRAIL_REVIEW_PASSWORD"])
    password.press("Enter")
    search = page.locator("#id_q")
    focus_field(search)
    shot("search", search)
    if page.locator("#catalog-filter-toggle").is_visible():
        page.locator("#catalog-filter-toggle").click()
    choice = page.locator("#id_availability-button")
    choice.hover()
    background = shot("filter", choice)
    if not baseline:
        expected_hover = {"light": "rgb(240, 238, 251)", "dark": "rgb(44, 41, 68)"}
        assert background == expected_hover[theme], background
    choice.press("Enter")
    options = page.locator("dialog[open] .catalog-choice-list")
    options.locator("button").nth(1).hover()
    shot("options", options)
    page.keyboard.press("Escape")
    expect(choice).to_be_focused()

    if page.locator("#navigation-open").is_visible():
        page.locator("#navigation-open").click()
    account = page.locator(".side-account:visible")
    account.hover()
    shot("account", account)
    account.click()
    photo = page.locator(".profile-photo")
    photo.hover()
    shot("avatar", photo)
    page.goto("/profile/settings/")
    settings = page.locator("#interface-theme-button")
    settings.hover()
    shot("theme", settings)
    if not baseline:
        settings.click()
        opposite = "Тёмная" if theme == "light" else "Светлая"
        page.get_by_role("button", name=opposite, exact=True).click()
        page.reload()
        expect(settings).to_contain_text(opposite)
    settings.click()
    page.get_by_role("button", name="Системная", exact=True).click()
    page.reload()
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        expect(page.locator("html")).to_have_attribute("data-theme", scheme)

    page.emulate_media(color_scheme=theme)
    for path in ("items/new", "items/00000001/edit", "places/new", "places/00000001/edit"):
        response = page.goto(f"/catalog/{path}/")
        assert response.ok, response.url
        focus_field(page.locator("#id_name"))
        dropdown = page.locator(".catalog-choice").first
        if dropdown.is_visible():
            dropdown.hover()
            dropdown.click()
            expect(page.locator("dialog[open] input[type=search]")).to_be_focused()
            page.keyboard.press("Escape")
            expect(dropdown).to_be_focused()
    if not baseline:
        page.context.clear_cookies()
        page.goto("/login/")
        page.locator('[name="username"]').fill("demo-employee")
        page.locator('[name="password"]').fill(os.getenv("QR_PHONE_PASSWORD", "qrtrail-demo-only"))
        page.locator('[name="password"]').press("Enter")
        expect(page.locator("#id_q")).to_be_visible()
        page.goto("/appeals/new/")
        focus_field(page.locator("textarea"))
        page.wait_for_function("navigator.serviceWorker.controller !== null")
        page.context.set_offline(True)
        page.goto("/profile/")
        expect(page.get_by_role("heading", name="Нет подключения к интернету")).to_be_visible()
        expect(page.locator("html")).to_have_attribute("data-theme", theme)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8030")
    parser.add_argument("--chromium")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--baseline", action="store_true", help="Capture the previous UI before fixes")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        for width, height in ((390, 844), (1366, 900)):
            for theme in ("light", "dark"):
                page = browser.new_page(base_url=args.url, color_scheme="dark",
                                        viewport={"width": width, "height": height})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                capture(page, args.output / f"{width}-{theme}", theme, args.baseline)
                assert not errors, errors
                page.context.close()
                print(width, theme, "OK")
        browser.close()


if __name__ == "__main__":
    main()
