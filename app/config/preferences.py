import json
from urllib.parse import urlencode
from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import get_language
from django.views.decorators.http import require_GET, require_POST
from django.utils.cache import patch_vary_headers

from .ui_language import ENGLISH


@require_GET
def settings_view(request):
    choice = request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME, "system")
    if choice not in ("ru", "en"):
        choice = "system"
    from .push import configuration
    push = configuration()
    return render(request, "ui_settings.html", {"language_choice": choice, "push_key": push["public"] if push else ""})


@require_POST
def language(request):
    choice = request.POST.get("language")
    page = request.POST.get("return_page", "")
    destination = reverse("ui_settings")
    if not request.user.is_authenticated and page in ("login", "register", "verify"):
        destination = reverse(page)
        login_next = request.POST.get("login_next", "")
        if page == "login" and login_next and url_has_allowed_host_and_scheme(
            login_next, {request.get_host()}, require_https=request.is_secure()
        ):
            destination += "?" + urlencode({"next": login_next})
    if request.headers.get("Accept") == "application/json":
        if choice not in ("ru", "en", "system"):
            return JsonResponse({"error": "invalid_language"}, status=400)
        response = JsonResponse({"language": choice})
        response["Cache-Control"] = "no-store"
    else:
        response = redirect(destination)
    if choice in ("ru", "en"):
        response.set_cookie(settings.LANGUAGE_COOKIE_NAME, choice,
                            max_age=365*24*60*60, samesite="Lax",
                            secure=settings.SESSION_COOKIE_SECURE)
    elif choice == "system":
        response.delete_cookie(settings.LANGUAGE_COOKIE_NAME, samesite="Lax")
    return response


@require_GET
def translations(request):
    english = (get_language() or "ru").startswith("en")
    data = ENGLISH if english else {}
    # JSON is used in an external script, never inline HTML.
    script = "window.uiText = function(s){return Object.prototype.hasOwnProperty.call(window.uiDictionary,s)?window.uiDictionary[s]:s;};\n"
    if not request.user.is_authenticated:
        script += "window.uiEnglish = " + json.dumps(ENGLISH, ensure_ascii=True) + ";\n"
        script += "window.uiDictionary = " + ("window.uiEnglish" if english else "{}") + ";"
    else:
        script += "window.uiDictionary = " + json.dumps(data, ensure_ascii=True) + ";"
    response = HttpResponse(script, content_type="application/javascript")
    response["Cache-Control"] = "private, no-store"
    patch_vary_headers(response, ["Cookie", "Accept-Language"])
    return response


@require_GET
def health(request):
    response = HttpResponse(status=204)
    response["Cache-Control"] = "no-store"
    return response


@require_GET
def guide(request):
    return render(request, "ui_guide.html")
