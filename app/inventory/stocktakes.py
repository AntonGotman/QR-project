"""Reconcile placement versions against a fixed set of places and an ordered movement log."""

from collections import Counter
from hashlib import sha256
import json
from uuid import uuid4

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from .issues import apply_issue
from .models import Event, Incident, Item, Observation, Place, Stocktake
from .services import (
    Action,
    Conflict,
    catalog_manager,
    lock_catalog,
    position_snapshot,
    record_movement,
)

UNCHECKED = "Не проверен"
PRESENT = "Наличие подтверждено"
MISSING = "Не найден"
ELSEWHERE = "Найден в другом месте"
REVIEW = "Требует уточнения"
DEPARTED = "Выбыл при проверке"
METHODS = {
    "qr": "QR",
    "manual": "Полный номер вручную",
    "missing": "Явная отметка отсутствия",
}


def stamp(value):
    return timezone.localtime(value).strftime("%d.%m.%Y %H:%M:%S %Z (%z)")


def person(user):
    return f"{user.full_name} · US {user.pk}"


def placement(item_id, name, place_id, version):
    return {
        "item": item_id,
        "name": name,
        "place": place_id,
        "version": version,
        "status": UNCHECKED,
    }


@transaction.atomic
def open_stocktake(actor_id, title, note, place_ids=None):
    clock = lock_catalog()
    actor = catalog_manager(actor_id)
    if not title.strip() or len(title) > 150 or len(note) > 240:
        raise Conflict("Укажите название до 150 символов и примечание до 240 символов.")
    places = Place.objects.defer("photo").order_by("pk")
    if place_ids is not None:
        places = places.filter(pk__in=place_ids)
    scope = {str(p.pk): str(p) for p in places}
    if not scope or (place_ids is not None and len(scope) != len(set(place_ids))):
        raise Conflict("Выберите существующие места.")
    if Stocktake.objects.filter(closed=None, places__in=scope).exists():
        raise Conflict("Одно из выбранных мест уже входит в открытую сверку.")
    baseline = [
        placement(i.pk, str(i), i.place_id, i.version)
        for i in Item.objects.filter(archived=False, holder=None, place_id__in=scope)
        .only("pk", "name", "place_id", "version")
        .order_by("pk")
    ]
    audit = Stocktake.objects.create(
        title=title.strip(),
        note=note.strip(),
        inspector=actor,
        scope=scope,
        baseline=baseline,
        start_sequence=clock.sequence,
    )
    audit.places.set(scope)
    return audit


def active_audit(pk):
    audit = get_object_or_404(Stocktake.objects.select_for_update(), pk=pk)
    if audit.closed:
        raise Conflict("Сверка уже завершена.")
    return audit


@transaction.atomic
def observe(actor_id, pk, item_id, place_id, method, key, note="", version=None):
    actor = catalog_manager(actor_id)
    audit = active_audit(pk)
    if method not in METHODS or str(place_id) not in audit.scope or len(note) > 240:
        raise Conflict("Проверьте место обхода, способ проверки и длину примечания.")
    previous = Observation.objects.filter(request_key=key).first()
    if previous:
        if (
            previous.stocktake_id,
            previous.actor_id,
            previous.item_id,
            previous.place_id,
            previous.method,
            previous.note,
        ) != (pk, actor_id, item_id, place_id, method, note):
            raise Conflict("Эта форма уже использована. Обновите ведомость.")
        return previous
    item = get_object_or_404(Item.objects.select_for_update(), pk=item_id)
    if item.archived:
        raise Conflict(
            "Экземпляр списан. Зарегистрируйте архивную находку через сканер."
        )
    if version is not None and item.version != version:
        raise Conflict("Размещение изменилось. Проверьте экземпляр ещё раз.")
    if method == "missing" and item.place_id != place_id:
        raise Conflict("Отсутствие отмечают только для ожидаемого размещения.")
    result = (
        "missing"
        if method == "missing"
        else ("seen" if item.place_id == place_id else "elsewhere")
    )
    obs = Observation.objects.create(
        stocktake=audit,
        actor=actor,
        item=item,
        place_id=place_id,
        version=item.version,
        expected=position_snapshot(item),
        method=method,
        result=result,
        note=note,
        request_key=key,
    )
    if item.missing and method != "missing":
        before = position_snapshot(item)
        item.missing = False
        item.save(update_fields=["missing"])
        event = Event.objects.create(
            actor=actor,
            item=item,
            subject=str(item),
            action="Наличие подтверждено при сверке",
            before={**before, "missing": True},
            after={**before, "missing": False},
            arguments={"stocktake": pk, "observation": obs.pk},
        )
        Incident.objects.filter(
            kind=Incident.Kind.MISSING, event__item=item, resolution=None
        ).update(resolution=event)
    return obs


@transaction.atomic
def correct_observation(actor_id, pk, observation_id, *, unattended=False):
    actor = catalog_manager(actor_id)
    audit = active_audit(pk)
    obs = get_object_or_404(
        Observation.objects.select_related("item", "place"),
        pk=observation_id,
        stocktake=audit,
    )
    if obs.correction_id:
        return obs.correction
    item = obs.item
    if obs.result != "elsewhere" or item.version != obs.version or item.archived:
        raise Conflict(
            "Для исправления требуется актуальное наблюдение в другом месте."
        )
    note = f"Сверка № {pk}, наблюдение № {obs.pk}. Физическое размещение подтверждено."
    if (
        audit.observations.filter(item=item, version=obs.version, pk__gt=obs.pk)
        .exclude(result=obs.result, place_id=obs.place_id)
        .exists()
    ):
        raise Conflict("Появилось другое наблюдение. Перепроверьте экземпляр.")
    if item.holder_id and not unattended:
        raise Conflict("Уточните, что предмет оставлен без держателя рядом.")
    if item.holder_id or obs.place.is_zone:
        # Record the finding first. The existing handoff requires a fresh destination scan.
        event = apply_issue(
            actor_id,
            {
                "action": "found",
                "item": item.pk,
                "version": item.version,
                "health": item.technical,
                "key": str(uuid4()),
                "finding": "unattended",
                "observation": "place",
                "place": obs.place_id,
                "note": note,
            },
        )
    else:
        action = Action.MOVE if item.place_id else Action.PLACE
        event = record_movement(
            actor_id,
            {
                "action": action,
                "item": item.pk,
                "version": item.version,
                "key": str(uuid4()),
                "place": obs.place_id,
            },
            note,
        )
    obs.correction = event
    obs.save(update_fields=["correction"])
    return event


def reconcile(audit, boundary):
    places = dict(audit.scope)
    rows = {(r["item"], r["version"]): dict(r) for r in audit.baseline}
    moves = []
    logs = Event.objects.filter(
        sequence__gt=audit.start_sequence, sequence__lte=boundary
    ).order_by("sequence")
    for e in logs:
        old, new = e.before, e.after
        if str(old["place"]) not in places and str(new["place"]) not in places:
            continue
        moves.append(
            {
                "seq": e.sequence,
                "subject": e.subject,
                "action": e.action,
                "before": old["label"],
                "after": new["label"],
                "time": stamp(e.created_at),
            }
        )
        previous = rows.get((e.item_id, old["version"]))
        if previous:
            previous["status"] = DEPARTED
        if str(new["place"]) in places and not new.get("archived"):
            rows[e.item_id, new["version"]] = placement(
                e.item_id, e.subject, new["place"], new["version"]
            )
    observations = []
    extra = {}
    last_seen = {}
    for o in audit.observations.select_related(
        "actor", "item", "place", "correction"
    ).order_by("pk"):
        key = (o.item_id, o.version)
        status = {"missing": MISSING, "seen": PRESENT, "elsewhere": ELSEWHERE}[o.result]
        evidence = (status, o.place_id)
        row = rows.get(key)
        if row is None:
            row = extra.setdefault(
                key,
                {
                    "name": str(o.item),
                    "version": o.version,
                    "expected": o.expected["label"],
                    "status": UNCHECKED,
                },
            )
        prior = last_seen.get(key)
        # Absence at the expected shelf and physical presence elsewhere agree.
        if prior and {prior[0], status} == {MISSING, ELSEWHERE}:
            evidence = prior if prior[0] == ELSEWHERE else evidence
            status_for_row = ELSEWHERE
        elif prior and prior != evidence and row["status"] != REVIEW:
            status_for_row = REVIEW
        else:
            status_for_row = status
        if row["status"] != DEPARTED:
            row["status"] = status_for_row
        last_seen[key] = evidence
        correction = ""
        if o.correction_id:
            correction = f"№ {o.correction_id} · {o.correction.action}"
            if hasattr(o.correction, "report") and o.correction.report.resolution_id:
                correction += f" → {o.correction.report.resolution.action}"
        observations.append(
            {
                "id": o.pk,
                "item": o.item_id,
                "name": str(o.item),
                "version": o.version,
                "place": str(o.place),
                "expected": o.expected["label"],
                "holder": o.expected["holder"],
                "method": METHODS[o.method],
                "result": status,
                "note": o.note,
                "by": person(o.actor),
                "time": stamp(o.created),
                "correction": correction,
            }
        )
    for row in rows.values():
        row["expected"] = places[str(row["place"])]
    counts = dict(Counter(r["status"] for r in rows.values()))
    return {
        "number": audit.pk,
        "title": audit.title,
        "note": audit.note,
        "inspector": person(audit.inspector),
        "opened": stamp(audit.opened),
        "scope": list(places.values()),
        "start": audit.start_sequence,
        "rows": list(rows.values()),
        "movements": moves,
        "observations": observations,
        "extra": list(extra.values()),
        "counts": counts,
        "incomplete": bool(
            counts.get(UNCHECKED)
            or counts.get(REVIEW)
            or any(r["status"] == REVIEW for r in extra.values())
        ),
    }


def fingerprint(report):
    return sha256(
        json.dumps(report, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


@transaction.atomic
def preview(actor_id, pk):
    clock = lock_catalog()
    catalog_manager(actor_id)
    audit = get_object_or_404(Stocktake, pk=pk)
    report = audit.snapshot or reconcile(audit, clock.sequence)
    return audit, report, fingerprint(report)


@transaction.atomic
def close_stocktake(actor_id, pk, digest, allow_partial):
    clock = lock_catalog()
    actor = catalog_manager(actor_id)
    audit = get_object_or_404(Stocktake.objects.select_for_update(), pk=pk)
    if audit.closed:
        return audit
    report = reconcile(audit, clock.sequence)
    if fingerprint(report) != digest:
        raise Conflict(
            "После предпросмотра ведомость изменилась. Проверьте новый итог."
        )
    if report["incomplete"] and not allow_partial:
        raise Conflict(
            "Есть непроверенные или спорные позиции. Подтвердите неполный охват или продолжите обход."
        )
    for row in report["rows"]:
        if row["status"] == MISSING:
            item = Item.objects.get(pk=row["item"])
            if item.version != row["version"] or item.place_id != row["place"]:
                raise Conflict("Изменилось ожидаемое размещение.")
            apply_issue(
                actor_id,
                {
                    "action": "missing",
                    "item": item.pk,
                    "version": item.version,
                    "health": item.technical,
                    "key": str(uuid4()),
                    "place": item.place_id,
                    "note": f"Итог сверки № {pk}",
                },
            )
    audit.closed = timezone.now()
    audit.snapshot = {
        **report,
        "closed": stamp(audit.closed),
        "closed_by": person(actor),
        "end": clock.sequence,
    }
    audit.save(update_fields=["closed", "snapshot"])
    return audit
