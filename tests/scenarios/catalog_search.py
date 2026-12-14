"""Check employee catalog in Chromium against MySQL records prepared before the update."""

import argparse
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from catalog_startup import checked_catalog_rows
from identify_drill import choose_file, log_in
from return_drill import post_from_browser

AVAILABLE = "12345678"
HELD = "00000234"
NAME_MATCH = "00000013"
PLACE = "00002345"
PLACE_NAME = "Стеллаж Север-2"
AWAITING = "00000014"
RELEASED = "00000015"
CATALOG_PATH = "/work/catalog/"
VIEWPORTS = ((390, 844), (1366, 900))

FIXTURE = """
from uuid import uuid4

import qrcode
from django.conf import settings
from django.contrib.auth import get_user_model

from accounts.models import AccessProfile
from accounts.testing import create_approved_profile
from catalog.labels import ITEM, label_value
from catalog.models import INSPECTION_DESK_NAME, Instance, Place
from movements.inspection import finish_inspection
from movements.models import MovementOperation

assert settings.DEMO_MODE
users = get_user_model().objects
holder = users.create_user(username="shift-holder")
administrator = users.create_user(username="catalog-fixture-admin")
profile = create_approved_profile(administrator)
profile.role = AccessProfile.Role.ADMINISTRATOR
profile.save(update_fields=["role"])
place = Place.objects.create(name="Стеллаж Север-2", number="00002345")
other = Place.objects.create(name="Шкаф М-234", number="00000012")
desk = Place.objects.create(name=INSPECTION_DESK_NAME, number="00000013", inspection_desk=True)
Place.objects.bulk_create([
    Place(name=f"Полка {index}", number=f"{index:08d}") for index in range(50, 90)
])
Instance.objects.create(name="Дрель Север", number="12345678", place=place)
Instance.objects.create(name="Дрель Север", number="00000234", holder=holder, position=Instance.Position.WITH_HOLDER)
Instance.objects.create(name="Набор М-234", number="00000013", place=other)
Instance.objects.create(name="Новая дрель до обновления", number="00000014", position=Instance.Position.AWAITING_PLACEMENT)
released = Instance.objects.create(
    name="Дрель после проверки до обновления", number="00000015", place=desk, position=Instance.Position.UNDER_INSPECTION,
)
finish_inspection(
    actor_id=administrator.pk, number=released.number, key=uuid4(), position_version=released.position_version,
    outcome=MovementOperation.Outcome.PASSED_RELEASED, place_number=None, reason="",
)
for number in ("00000014", "00000015"):
    qrcode.make(label_value(ITEM, number)).save(f"/tmp/catalog-{number}.png")
"""


def prepare_records(compose, labels):
    subprocess.run([*compose, "exec", "-T", "web", "python", "app/manage.py", "seed_demo", "--legacy"], check=True)
    subprocess.run(
        [*compose, "exec", "-T", "web", "python", "app/manage.py", "shell"], input=FIXTURE, text=True, check=True,
    )
    labels.mkdir(parents=True, exist_ok=True)
    for number in (AWAITING, RELEASED):
        subprocess.run(
            [*compose, "cp", f"web:/tmp/catalog-{number}.png", str(labels / f"{number}.png")], check=True,
        )


def search(page, query):
    page.get_by_label("Найти инструмент или место").fill(query)
    page.get_by_role("button", name="Найти", exact=True).click()


def open_catalog(page, url):
    page.goto(f"{url}/work/catalog/")
    expect(page.get_by_role("heading", name="Каталог", exact=True)).to_be_visible()


def check_navigation(page, url, viewport):
    open_catalog(page, url)
    if viewport[0] <= 820:
        page.get_by_text("Меню", exact=True).click()
    expect(page.get_by_role("link", name="Сканер", exact=True)).to_be_visible()
    expect(page.get_by_role("link", name="Мои предметы")).to_be_visible()
    if viewport[0] <= 820:
        page.get_by_role("button", name="Свернуть").click()
    search(page, "234")
    available = page.get_by_role("link", name=f"Дрель Север · {AVAILABLE}")
    held = page.get_by_role("link", name=f"Дрель Север · {HELD}")
    expect(available.get_by_text("Доступен", exact=True)).to_be_visible()
    expect(held.get_by_text("У держателя", exact=True)).to_be_visible()
    expect(held.get_by_text("shift-holder", exact=True)).to_be_visible()
    expect(page.get_by_role("link", name=f"Набор М-234 · {NAME_MATCH}")).to_be_visible()
    expect(page.get_by_role("link", name="Шкаф М-234")).to_be_visible()
    expect(page.get_by_role("link", name=PLACE_NAME)).to_be_visible()
    for row, number in ((available, AVAILABLE), (held, HELD)):
        expect(row.get_by_text(number, exact=True)).to_be_visible()
        expect(row.locator(".catalog-number strong")).to_have_text(number[-4:])

    search(page, "др-сев")
    expect(available).to_be_visible()
    expect(held).to_be_visible()
    if viewport[0] < 820:
        page.get_by_role("button", name="Фильтры", exact=True).click()
    availability = page.get_by_role("button", name="Доступность:")
    availability.focus()
    availability.press("Enter")
    page.keyboard.press("Escape")
    expect(availability).to_be_focused()
    availability.click()
    page.get_by_role("button", name="Только доступные", exact=True).click()
    place = page.get_by_role("button", name="Место:")
    place.click()
    page.get_by_role("searchbox", name="Найти место в списке").fill("север")
    page.get_by_role("button", name=f"{PLACE_NAME} · {PLACE}").click()
    page.get_by_role("button", name="Найти", exact=True).click()
    expect(available).to_be_visible()
    expect(held).to_have_count(0)

    available.click()
    expect(page.get_by_text(AVAILABLE, exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="Взять", exact=True)).to_have_count(0)
    page.locator("dl").get_by_role("link", name=PLACE_NAME).click()
    expect(page.get_by_role("heading", name=PLACE_NAME)).to_be_visible()
    expect(available).to_be_visible()
    back = page.get_by_role("link", name="Назад", exact=True)
    back.click()
    expect(page.get_by_role("region", name="Экземпляр")).to_be_visible()
    back.click()
    assert parse_qs(urlsplit(page.url).query) == {
        "q": ["др-сев"], "availability": ["available"], "place": [PLACE], "view": ["list"],
    }
    if viewport[0] < 820:
        page.get_by_role("button", name="Фильтры", exact=True).click()
    expect(page.get_by_label("Найти инструмент или место")).to_have_value("др-сев")
    expect(availability).to_have_text("Только доступные")
    expect(place).to_have_text(f"{PLACE_NAME} · {PLACE}")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")

    search(page, "нет-совпадений")
    expect(page.get_by_role("heading", name="Ничего не найдено")).to_be_visible()
    print(f"Catalog {viewport[0]}x{viewport[1]}: substring, fragments, filters, card, place, preserved state and no results.")


def check_preexisting_items(page, url, compose, labels):
    for number, previous_events in ((AWAITING, 0), (RELEASED, 1)):
        before = checked_catalog_rows(compose)
        assert post_from_browser(page, f"{url}/items/{number}/take/", {"key": str(uuid4())}).status == 409
        assert checked_catalog_rows(compose) == before
        page.goto(f"{url}/scanner/")
        choose_file(page, labels / f"{number}.png")
        expect(page.get_by_text("Не размещено", exact=True)).to_be_visible()
        expect(page.get_by_text(number, exact=True)).to_be_visible()
        history = page.get_by_role("region", name="История")
        expect(history.get_by_role("listitem")).to_have_count(previous_events)
        assert checked_catalog_rows(compose) == before
        page.get_by_role("button", name="Взять", exact=True).click()
        expect(page.get_by_text("Предмет у вас.", exact=True)).to_be_visible()
        expect(history.get_by_role("listitem")).to_have_count(previous_events + 1)
        expect(history.get_by_text("Выдача · demo-employee", exact=False)).to_have_count(1)
    print("Pre-update awaiting and released records: direct POST refused before scan, each confirmed issue wrote one event.")


def check_catalog(args, compose):
    before = checked_catalog_rows(compose)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        for width, height in VIEWPORTS:
            page = browser.new_page(viewport={"width": width, "height": height})
            log_in(page, args.url)
            check_navigation(page, args.url, (width, height))
            page.close()
        assert checked_catalog_rows(compose) == before
        print("Browsing preserved catalog, movement operations and events byte for byte.")

        employee = browser.new_page()
        log_in(employee, args.url)
        check_preexisting_items(employee, args.url, compose, args.labels)
        browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compose-project", required=True)
    parser.add_argument("--url", default="http://127.0.0.1:8030")
    parser.add_argument("--chromium")
    parser.add_argument("--labels", type=Path, required=True)
    parser.add_argument("--prepare", action="store_true", help="Fill a dedicated empty stand before updating its image.")
    args = parser.parse_args()
    compose = ["docker", "compose", "-p", args.compose_project]
    if args.prepare:
        prepare_records(compose, args.labels)
    else:
        check_catalog(args, compose)


if __name__ == "__main__":
    main()
