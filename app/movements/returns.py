from uuid import uuid4

from django.db import transaction

from catalog.labels import ITEM, PLACE, InvalidLabel
from catalog.models import Place

from .commands import MovementConflict, lock_employee, lock_instance, previous_outcome, record_movement
from .models import MovementOperation

RETURN_SCAN = "return_scan_v2"
START_RETURN = "Начните возврат этого предмета из «Моих предметов»."
SCAN_ITEM = "Теперь отсканируйте метку возвращаемого предмета."
SCAN_PLACE = "Сначала отсканируйте метку места, куда возвращаете предмет."
NOT_HOLDER = "Возврат доступен только текущему держателю предмета."
STALE_RETURN = "Положение предмета изменилось. Начните возврат заново."
LOST_RETURN = "Обычный возврат утерянного предмета недоступен."


def new_return(instance):
    return {
        "key": str(uuid4()),
        "instance_id": instance.pk,
        "number": instance.number,
        "position_version": instance.position_version,
        "item_scanned": False,
        "place_id": None,
        "place_number": None,
    }


def get_return(session, number, key):
    scan = session.get(RETURN_SCAN)
    if not scan or scan["key"] != str(key) or scan["number"] != number:
        raise MovementConflict(START_RETURN)
    return scan


def check_holder(instance, actor_id, scan=None):
    if instance.holder_id != actor_id:
        raise MovementConflict(NOT_HOLDER)
    if instance.is_lost:
        raise MovementConflict(LOST_RETURN)
    if scan and instance.position_version != scan["position_version"]:
        raise MovementConflict(STALE_RETURN)


def accept_item_label(scan, label):
    if label.kind != ITEM:
        raise InvalidLabel("Это метка места. Сканируйте метку возвращаемого предмета.")
    if label.number != scan["number"]:
        raise InvalidLabel("Это другой предмет. Сканируйте метку выбранного экземпляра.")
    return {**scan, "item_scanned": True}


def accept_place_label(scan, label):
    if label.kind != PLACE:
        raise InvalidLabel("Это метка предмета. Сканируйте метку места возврата.")
    place = Place.objects.filter(number=label.number).first()
    if place is None:
        raise InvalidLabel("Место с таким номером не найдено. Проверьте метку места.")
    if place.inspection_desk:
        raise InvalidLabel("Стол администратора предназначен для приёма на проверку.")
    return {**scan, "place_id": place.pk, "place_number": place.number}


@transaction.atomic
def return_instance(*, actor_id, number, key, place_number, session):
    actor = lock_employee(actor_id)
    action = MovementOperation.Action.RETURN
    previous = previous_outcome(actor, key, action, number, place_number)
    if previous is not None:
        return previous

    scan = get_return(session, number, key)
    instance = lock_instance(number, instance_id=scan["instance_id"], error=START_RETURN)
    check_holder(instance, actor.pk, scan)
    if not scan["place_id"]:
        raise MovementConflict(SCAN_PLACE)
    if not scan["item_scanned"]:
        raise MovementConflict(SCAN_ITEM)
    if scan["place_number"] != place_number:
        raise MovementConflict("Место подтверждения не совпадает с отсканированной меткой.")

    place = Place.objects.select_for_update().filter(
        pk=scan["place_id"], number=place_number, inspection_desk__isnull=True,
    ).first()
    if place is None:
        raise MovementConflict("Место возврата недоступно. Начните возврат заново.")

    return record_movement(
        actor=actor, key=key, action=action, instance=instance,
        place=place, outcome=MovementOperation.Outcome.RETURNED,
    )
