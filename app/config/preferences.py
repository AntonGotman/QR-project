import json
from urllib.parse import urlencode
from django.conf import settings
from django.http import HttpResponse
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
    return render(request, "ui_settings.html", {"language_choice": choice})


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
    data = ENGLISH if (get_language() or "ru").startswith("en") else {}
    # JSON is used in an external script, never inline HTML.
    response = HttpResponse("window.uiText = function(s){return Object.prototype.hasOwnProperty.call(window.uiDictionary,s)?window.uiDictionary[s]:s;};\nwindow.uiDictionary = " +
                            json.dumps(data, ensure_ascii=True) + ";",
                            content_type="application/javascript")
    response["Cache-Control"] = "private, no-store"
    patch_vary_headers(response, ["Cookie", "Accept-Language"])
    return response
