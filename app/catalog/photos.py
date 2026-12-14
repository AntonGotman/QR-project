from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from PIL import Image

from accounts.access import VIEW_INSTANCE, approved_for
from accounts.models import AccessProfile
from photos import oriented_photo, webp

from .models import CardPhoto, Instance


def prepare_photo(upload):
    try:
        image = oriented_photo(upload, formats=("JPEG", "PNG", "WEBP"))
        return {"image": webp(image, 1600), "thumbnail": webp(image, 180, quality=76)}
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise ValidationError("Не удалось прочитать фото. Выберите JPEG, PNG или WebP.") from error


def apply_photo(form):
    replacement = form.cleaned_data.get("photo_file")
    if not replacement and not form.cleaned_data.get("remove_photo"):
        return None

    record = form.instance
    owner = {"instance": record} if isinstance(record, Instance) else {"place": record}
    deleted, _ = CardPhoto.objects.filter(**owner).delete()
    if replacement:
        CardPhoto.objects.create(**owner, **replacement)
        action = "Заменена" if deleted else "Добавлена"
    elif deleted:
        action = "Удалена"
    else:
        return None
    return {"field": "Фотография", "before": "Была" if deleted else "Нет", "after": action}


@never_cache
@login_required
@require_safe
def picture(request, photo_id, *, thumbnail=False):
    user = request.user
    if not approved_for(user, AccessProfile.Role.ADMINISTRATOR) and not (
        approved_for(user, AccessProfile.Role.EMPLOYEE) and user.has_perm(VIEW_INSTANCE)
    ):
        raise PermissionDenied
    field = "thumbnail" if thumbnail else "image"
    content = get_object_or_404(CardPhoto.objects.values_list(field, flat=True), pk=photo_id)
    return HttpResponse(bytes(content), content_type="image/webp")
