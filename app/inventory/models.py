import secrets

from django.conf import settings
from django.db import IntegrityError, models, router, transaction
from django.db.models import Q
from django.utils import timezone


class CatalogClock(models.Model):
    """All catalog mutations take this short-lived lock before changing inventory."""

    sequence = models.PositiveBigIntegerField(default=0)


class Category(models.Model):
    name = models.CharField("Название", max_length=120)
    parent = models.ForeignKey(
        "self",
        verbose_name="Родительская категория",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
    )

    def __str__(self):
        return f"{self.name} · К-{self.pk}"


class PlaceType(models.Model):
    name = models.CharField("Тип места", max_length=80, unique=True)

    def __str__(self):
        return self.name


class NumberedObject(models.Model):
    public_number = models.PositiveBigIntegerField(unique=True, editable=False)

    class Meta:
        abstract = True

    @property
    def printed_number(self):
        return f"{self.public_number:010d}"

    def __str__(self):
        if self.public_number is None:
            return self.name
        return f"{self.name} · ID {self.printed_number}"

    def save(self, *args, **kwargs):
        if not self._state.adding or self.public_number is not None:
            return super().save(*args, **kwargs)
        db = kwargs.get("using") or router.db_for_write(type(self), instance=self)
        for attempt in range(16):
            self.public_number = self.number_start + secrets.randbelow(5_000_000_000)
            if self.number_start == 0 and Event.objects.using(db).filter(
                action="Удаление · Карточка предмета",
                arguments__deleted_public_number=self.public_number,
            ).exists():
                continue
            try:
                with transaction.atomic(using=db):
                    return super().save(*args, **kwargs)
            except IntegrityError:
                duplicate = type(self).objects.using(db).filter(public_number=self.public_number)
                if attempt == 15 or not duplicate.exists():
                    raise
        raise IntegrityError("Unable to allocate a unique unused public number")


class Place(NumberedObject):
    number_start = 5_000_000_000

    class Meta:
        constraints = [
            models.CheckConstraint(name="place_number_range",
                                   condition=Q(public_number__range=(5_000_000_000, 9_999_999_999))),
        ]

    description = models.TextField("Описание", blank=True, default="")
    photo = models.BinaryField(null=True)
    name = models.CharField("Название", max_length=150)
    kind = models.ForeignKey(PlaceType, on_delete=models.PROTECT)
    is_zone = models.BooleanField("Зона сдачи администратору", default=False)


class Item(NumberedObject):
    number_start = 0

    class Kind(models.TextChoices):
        SINGLE = "single", "Экземпляр"
        KIT = "kit", "Комплект"

    class Technical(models.TextChoices):
        READY = "ready", "Исправен"
        CHECK = "check", "Требует проверки"
        BROKEN = "broken", "Неисправен"

    name = models.CharField("Название", max_length=150, db_index=True)
    kind = models.CharField("Вид", max_length=10, choices=Kind, default=Kind.SINGLE)
    category = models.ForeignKey(
        Category,
        null=True,
        blank=True,
        verbose_name="Категория",
        on_delete=models.PROTECT,
    )
    description = models.TextField("Описание и состав комплекта", blank=True)
    photo = models.BinaryField(null=True)
    unrestricted = models.BooleanField(default=True)
    allowed_types = models.ManyToManyField(PlaceType, blank=True)
    allowed_places = models.ManyToManyField(
        Place, blank=True, related_name="permitted_items"
    )

    place = models.ForeignKey(
        Place, null=True, blank=True, on_delete=models.PROTECT, related_name="items"
    )
    holder = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="held_items",
    )
    period = models.OneToOneField(
        "UsePeriod", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    version = models.PositiveBigIntegerField(default=0)
    catalog_revision = models.PositiveBigIntegerField(default=0)
    technical = models.CharField(
        max_length=8, choices=Technical, default=Technical.READY
    )
    archived = models.BooleanField(default=False)
    missing = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(name="item_number_range",
                                   condition=Q(public_number__range=(0, 4_999_999_999))),
            models.CheckConstraint(
                name="inventory_valid_custody",
                condition=(
                    Q(holder__isnull=True, period__isnull=True)
                    | Q(holder__isnull=False, period__isnull=False, place__isnull=True)
                ),
            )
        ]

    @property
    def position(self):
        if self.holder_id:
            return f"В работе у US {self.holder.us}"
        if self.place_id:
            return f"Зарегистрирован в месте «{self.place}»"
        return "Место не назначено"

    def permits(self, place):
        return not place.is_zone and (
            self.unrestricted
            or self.allowed_types.filter(pk=place.kind_id).exists()
            or self.allowed_places.filter(pk=place.pk).exists()
        )


class UsePeriod(models.Model):
    item = models.ForeignKey(Item, related_name="periods", on_delete=models.PROTECT)
    source = models.ForeignKey(Place, on_delete=models.PROTECT)
    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True)

    @property
    def duration(self):
        return str((self.ended_at or timezone.now()) - self.started_at).split(".")[0]


class Event(models.Model):
    transfer = models.ForeignKey("Transfer", null=True, on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    item = models.ForeignKey(
        Item, null=True, on_delete=models.PROTECT, related_name="events"
    )
    created_at = models.DateTimeField(default=timezone.now)
    action = models.CharField(max_length=64)
    subject = models.CharField(max_length=200)
    before = models.JSONField(default=dict)
    after = models.JSONField(default=dict)
    reason = models.CharField(max_length=240, blank=True)
    request_key = models.UUIDField(null=True)
    arguments = models.JSONField(default=dict)
    sequence = models.PositiveBigIntegerField(null=True, unique=True)
    period = models.ForeignKey(UsePeriod, null=True, on_delete=models.PROTECT)

    class Meta:
        ordering = ["-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["actor", "request_key"], name="inventory_actor_request"
            )
        ]


class Transfer(models.Model):
    class State(models.TextChoices):
        WAITING = "waiting", "Ожидает подтверждения"
        DONE = "done", "Завершена"
        CANCELLED = "cancelled", "Отменена"

    id = models.UUIDField(primary_key=True, editable=False)
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sent_transfers",
    )
    receiver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="received_transfers",
    )
    state = models.CharField(max_length=12, choices=State, default=State.WAITING)
    screen = models.UUIDField(editable=False)
    live_until = models.DateTimeField()
    reason = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True)


class TransferLine(models.Model):
    transfer = models.ForeignKey(
        Transfer, related_name="lines", on_delete=models.PROTECT
    )
    item = models.ForeignKey(
        Item, related_name="transfer_lines", on_delete=models.PROTECT
    )
    version = models.PositiveBigIntegerField()
    name = models.CharField(max_length=150)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["transfer", "item"], name="inventory_transfer_line"
            )
        ]


class Incident(models.Model):
    class Kind(models.TextChoices):
        MISSING = "missing", "Не найден"
        FOUND = "found", "Находка"
        FAULT = "fault", "Техническая проверка"
        ARCHIVED = "archived", "Найден списанный предмет"

    kind = models.CharField(max_length=10, choices=Kind)
    event = models.OneToOneField(Event, on_delete=models.PROTECT, related_name="report")
    observed_place = models.ForeignKey(Place, null=True, on_delete=models.PROTECT)
    resolution = models.ForeignKey(
        Event, null=True, on_delete=models.PROTECT, related_name="resolved_incidents"
    )
    read_at = models.DateTimeField(null=True)


class Notice(models.Model):
    class Kind(models.TextChoices):
        INFO = "info", "Сообщение"
        WARNING = "warning", "Предупреждение"
        FINISH = "finish", "Требование завершить работу"
        SYSTEM = "system", "Событие учёта"

    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sent_notices"
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="notices"
    )
    kind = models.CharField(max_length=10, choices=Kind)
    text = models.CharField(max_length=1000, blank=True)
    event = models.ForeignKey(Event, null=True, on_delete=models.PROTECT)
    request_key = models.UUIDField(null=True, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    acknowledged_at = models.DateTimeField(null=True)
    released_at = models.DateTimeField(null=True)
    released_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.PROTECT,
        related_name="released_notices",
    )


class Stocktake(models.Model):
    title = models.CharField(max_length=150)
    inspector = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    note = models.CharField(max_length=240, blank=True)
    places = models.ManyToManyField(Place)
    scope = models.JSONField()
    baseline = models.JSONField()
    opened = models.DateTimeField(default=timezone.now)
    start_sequence = models.PositiveBigIntegerField()
    closed = models.DateTimeField(null=True)
    snapshot = models.JSONField(null=True)
    pdf = models.BinaryField(null=True)


class Observation(models.Model):
    stocktake = models.ForeignKey(
        Stocktake, related_name="observations", on_delete=models.PROTECT
    )
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    item = models.ForeignKey(Item, on_delete=models.PROTECT)
    place = models.ForeignKey(Place, on_delete=models.PROTECT)
    version = models.PositiveBigIntegerField()
    expected = models.JSONField()
    method = models.CharField(max_length=12)
    result = models.CharField(max_length=12)
    note = models.CharField(max_length=240, blank=True)
    created = models.DateTimeField(default=timezone.now)
    request_key = models.UUIDField(unique=True)
    correction = models.ForeignKey(Event, null=True, on_delete=models.PROTECT)


class PushSubscription(models.Model):
    # Bound to an authenticated session, so logout or expiry revokes delivery.
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    session_key = models.CharField(max_length=40)
    endpoint_hash = models.CharField(max_length=64, unique=True)
    subscription = models.JSONField()
    language = models.CharField(max_length=2, default="ru")
    last_notice_id = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
