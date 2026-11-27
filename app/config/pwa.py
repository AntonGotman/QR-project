from io import BytesIO
from functools import lru_cache

from django.http import Http404, HttpResponse, JsonResponse
from django.urls import reverse
from django.views.decorators.http import require_GET
from PIL import Image, ImageDraw
from django.utils.translation import get_language
from django.utils.cache import patch_vary_headers
from .ui_language import ui


@require_GET
def manifest(request):
    response = JsonResponse({
        "id": "/", "name": ui("QR-учёт оборудования"), "short_name": ui("QR-учёт"),
        "lang": get_language() or "ru", "start_url": "/", "scope": "/", "display": "standalone",
        "background_color": "#f5f4fa", "theme_color": "#5548c8",
        "icons": [
            {"src": reverse("app_icon", args=[size]), "sizes": f"{size}x{size}",
             "type": "image/png", "purpose": "any maskable"}
            for size in (192, 512)
        ],
    }, content_type="application/manifest+json")
    patch_vary_headers(response, ["Cookie", "Accept-Language"])
    return response


@lru_cache(maxsize=2)
def icon_bytes(size):
    image = Image.new("RGB", (size, size), "#5548c8")
    draw = ImageDraw.Draw(image)
    def rect(x, y, w, h, color):
        draw.rectangle((round(x*size), round(y*size), round((x+w)*size)-1,
                        round((y+h)*size)-1), fill=color)
    for x, y in ((.27,.27),(.55,.27),(.27,.55)):
        rect(x,y,.18,.18,"white")
        rect(x+.045,y+.045,.09,.09,"#5548c8")
    for x,y in ((.55,.55),(.67,.55),(.61,.61),(.55,.67),(.67,.67)):
        rect(x,y,.06,.06,"white")
    buffer = BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


@require_GET
def icon(request, size):
    if size not in (192, 512):
        raise Http404
    response = HttpResponse(icon_bytes(size), content_type="image/png")
    response["Cache-Control"] = "public, max-age=86400"
    return response


@require_GET
def worker(request):
    # Network-only: never cache authenticated pages, QR codes, photos or writes.
    script = """
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));
self.addEventListener('push', event => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch {}
  const english = data.lang === 'en';
  event.waitUntil(self.registration.showNotification(english ? 'QR Inventory' : 'QR-учёт', {
    body: english ? 'You have new notifications.' : 'У вас новые уведомления.',
    icon: '/app-icon/192.png', tag: 'qr-notices'
  }));
});
self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil(clients.matchAll({type:'window',includeUncontrolled:true}).then(async windows => {
    for (const client of windows) {
      if (new URL(client.url).origin === self.location.origin) {
        await client.navigate('/notices/'); return client.focus();
      }
    }
    return clients.openWindow('/notices/');
  }));
});
self.addEventListener('fetch', event => {
  if (event.request.mode !== 'navigate' || event.request.method !== 'GET') return;
  event.respondWith(fetch(event.request).catch(() => new Response(
    '<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Нет связи</title><main style="font:16px system-ui;max-width:420px;margin:60px auto;padding:20px"><h1>Нет подключения</h1><p>Для безопасной работы QR-учёта требуется связь с сервером.</p><a href="/">Повторить</a></main></html>',
    {status:503,headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store'}}
  )));
});
"""
    response = HttpResponse(script, content_type="application/javascript")
    response["Cache-Control"] = "no-cache"
    return response
