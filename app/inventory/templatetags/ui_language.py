from django import template
from django.conf import settings
from django.forms import ModelChoiceField
from django.utils.translation import get_language, override
from django.utils.html import format_html
from config.ui_language import ui

register = template.Library()
register.filter("ui", ui)
register.simple_tag(ui, name="tr")


@register.simple_tag(takes_context=True)
def current_language_choice(context):
    request = context.get("request")
    choice = request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME, "system") if request else "system"
    return choice if choice in ("ru", "en") else "system"


@register.simple_tag
def localize_form(form):
    if not form or not hasattr(form, "fields") or not (get_language() or "ru").startswith("en"):
        return ""
    for field in form.fields.values():
        if field.label:
            field.label = ui(field.label)
        if field.help_text:
            field.help_text = ui(field.help_text)
        for attr in ("placeholder", "title", "aria-label"):
            if attr in field.widget.attrs:
                field.widget.attrs[attr] = ui(field.widget.attrs[attr])
        if hasattr(field, "choices") and not isinstance(field, ModelChoiceField):
            def translate_choices(choices):
                return [(key, translate_choices(label) if isinstance(label, (list, tuple)) else ui(label))
                        for key, label in choices]
            field.choices = translate_choices(field.choices)
    for errors in form.errors.as_data().values():
        for error in errors:
            # Django formats ValidationError.params lazily. Translate the final
            # message first (including known dynamic patterns), preserving the
            # code and leaving untranslated errors' parameters intact.
            if not hasattr(error, "message"):
                continue
            rendered = next(iter(error))
            translated = ui(rendered)
            if translated != rendered:
                error.message = translated
                error.params = None
            else:
                error.message = ui(error.message)
    return ""


def language_pair(value):
    with override("ru"):
        ru = ui(value)
    with override("en"):
        en = ui(value)
    return ru, en


@register.simple_tag
def live_text(value):
    ru, en = language_pair(value)
    current = en if (get_language() or "ru").startswith("en") else ru
    return format_html('<span data-lang-ru="{}" data-lang-en="{}">{}</span>', ru, en, current)


@register.simple_tag
def live_label(field):
    return field.label_tag(contents=live_text(field.label))


@register.simple_tag
def live_errors(errors):
    rows = []
    english = (get_language() or "ru").startswith("en")
    for error in errors.as_data():
        with override("ru"):
            ru = [ui(message) for message in error]
        with override("en"):
            en = [ui(message) for message in error]
        for russian, translated in zip(ru, en):
            rows.append({"code": error.code or "", "ru": russian, "en": translated,
                         "current": translated if english else russian})
    return rows
