"""Run on an isolated stand with seed_demo --legacy and a first administrator."""

import argparse
import os
import re
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from identify_drill import choose_file, log_in


def create(page, collection, name):
    page.goto(f"/catalog/{collection}/new/")
    expect(page.locator('[name="number"]')).to_have_count(0)
    page.locator("#id_name").fill(name)
    page.get_by_role("button", name="Создать", exact=True).click()
    expect(page).to_have_url(re.compile(rf"/catalog/{collection}/[0-9]{{10}}/"))
    return page.url.split("/")[-2]


def print_label(page, output, kind, number):
    page.goto(f"/catalog/labels/{kind}/{number}/")
    label = page.locator(".label-preview > svg")
    expect(label).to_contain_text("ID " + number[:-4])
    expect(label).to_contain_text(number[-4:])
    # Measure text in SVG millimetres against the badge and the QR rectangle.
    assert label.evaluate("""svg => {
        const [prefix, suffix] = svg.querySelectorAll(":scope > text");
        const box = prefix.getBBox();
        return box.x > 25.45 && box.y + box.height < 9.5 && suffix.getBBox().width < 38;
    }""")
    base = output / f"{kind}-{len(number)}"
    label.screenshot(path=base.with_suffix(".png"))
    page.pdf(path=base.with_suffix(".pdf"), width="59mm", height="50mm", print_background=True)
    for ext in ("svg", "png"):
        link = page.locator(f'a[download][href$=".{ext}"]')
        url = link.get_attribute("href")
        first = page.request.get(url)
        assert first.ok and first.body() == page.request.get(url).body()
        (output / f"{kind}-{number}.{ext}").write_bytes(first.body())


def issue_and_return(page, output, item, place):
    page.goto("/scanner/")
    code = output / f"item-{item}.png"
    choose_file(page, code)
    expect(page).to_have_url(re.compile(f"/items/{item}/$"))
    page.get_by_role("button", name="Взять", exact=True).click()
    page.wait_for_load_state()
    page.goto("/my-items/")
    page.locator(f'form[action$="/{item}/return/"] button').click()
    with page.expect_navigation():
        choose_file(page, output / f"place-{place}.png")
    choose_file(page, code)
    confirm = page.get_by_role("button", name="Подтвердить возврат")
    expect(confirm).to_be_visible()
    expect(page.locator('[name="place"]')).to_have_value(place)
    confirm.click()
    expect(page.locator(".location-link")).to_contain_text(place)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8030")
    parser.add_argument("--chromium")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        admin = browser.new_page(base_url=args.url, viewport={"width": 1366, "height": 900}, device_scale_factor=3)
        admin.goto("/login/")
        admin.locator('[name="username"]').fill(os.environ["QRTRAIL_REVIEW_USER"])
        admin.locator('[name="password"]').fill(os.environ["QRTRAIL_REVIEW_PASSWORD"])
        admin.get_by_role("button", name="Войти").click()
        expect(admin.locator("#id_q")).to_be_visible()
        place = create(admin, "places", "Ящик")
        item = create(admin, "items", "Рулетка")
        assert item != place
        for kind, number in (("item", item), ("place", place)):
            print_label(admin, args.output, kind, "00000002")
            print_label(admin, args.output, kind, number)
        admin.goto("/users/")
        number = re.search(r"US ([0-9]{8})", admin.locator(".user-row").first.inner_text())[1]
        admin.locator("#user-number").fill("US-" + number)
        admin.locator("#user-number").press("Enter")
        expect(admin.locator(".user-row")).to_have_count(1)
        staff = browser.new_page(base_url=args.url, viewport={"width": 390, "height": 844})
        log_in(staff, args.url, password=os.getenv("QR_PHONE_PASSWORD", "qrtrail-demo-only"))
        for drill, destination in (("00000002", "00000002"), (item, place)):
            staff.goto("/work/catalog/")
            staff.locator("#id_q").fill(drill[2:7])
            staff.locator("#id_q").press("Enter")
            expect(staff.locator(f'a[href*="/items/{drill}/"]').first).to_be_visible()
            issue_and_return(staff, args.output, drill, destination)
            print("Issued and returned", drill, destination)
        browser.close()


if __name__ == "__main__":
    main()
