import json
import re
from pathlib import Path
from django.utils.translation import get_language

ENGLISH = json.loads(Path(__file__).with_name("ui_strings.json").read_text(encoding="utf-8"))


def ui(value):
    if value is None:
        return ""
    text = str(value)
    if not (get_language() or "ru").startswith("en"):
        return text
    if text in ENGLISH:
        return ENGLISH[text]
    # Translate only known system-generated patterns, preserving names and IDs.
    for pattern, replacement in (
        (r"В работе у US (.+)", r"In use by US \1"),
        (r"Зарегистрирован в месте «(.+)»", r"Registered at “\1”"),
        (r"Введите шестизначный код из письма на (.+)\.", r"Enter the six-digit code emailed to \1."),
        (r"Не менее (\d+) символов\. Не используйте только цифры, распространённые пароли или личные данные\.", r"At least \1 characters. Avoid numeric-only, common passwords and personal information."),
        (r"Правила обновлены у (\d+) предметов\.", r"Rules updated for \1 items."),
    ):
        if re.fullmatch(pattern, text):
            return re.sub(pattern, replacement, text)
    return text
