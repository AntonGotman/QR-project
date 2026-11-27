from django import template
from django.conf import settings
from django.forms import ModelChoiceField
from django.utils.translation import get_language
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
        if hasattr(field, "choices") and not isinstance(field, ModelChoiceField):
            def translate_choices(choices):
                return [(key, translate_choices(label) if isinstance(label, (list, tuple)) else ui(label))
                        for key, label in choices]
            field.choices = translate_choices(field.choices)
    for errors in form.errors.as_data().values():
        for error in errors:
            if hasattr(error, "message"):
                error.message = ui(error.message)
    return ""
