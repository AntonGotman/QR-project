import re
from uuid import uuid4

from django.core.exceptions import PermissionDenied
from django.db.models import Case, When, Value, IntegerField
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from weasyprint import HTML

from accounts.administration import manager_only
from .labels import parse_label, public_number
from .models import Item, Place, Stocktake
from .services import Conflict
from .stocktakes import (
    close_stocktake,
    UNCHECKED, REVIEW, DEPARTED, PRESENT, MISSING, ELSEWHERE,
    correct_observation,
    observe,
    open_stocktake,
    preview,
)
from .views import pack, unpack


def form_ticket(request, audit, place, **data):
    return pack(
        {
            "step": "count",
            "actor": request.user.pk,
            "audit": audit.pk,
            "place": place,
            "key": str(uuid4()),
            **data,
        }
    )


def inspection_url(pk, place):
    return reverse("stocktake", args=[pk]) + f"?place={place}"


@manager_only
@require_http_methods(["GET", "POST"])
def index(request):
    error = None
    if request.method == "POST":
        try:
            selected = request.POST.getlist("places")
            if not all(s.isdecimal() and len(s) <= 18 for s in selected):
                raise Conflict("Выберите места из списка.")
            ids = None if request.POST.get("all") else list(map(int, selected))
            audit = open_stocktake(
                request.user.pk,
                request.POST.get("title", ""),
                request.POST.get("note", ""),
                ids,
            )
            return redirect("stocktake", pk=audit.pk)
        except Conflict as exc:
            error = str(exc)
    return render(
        request,
        "inventory/stocktakes.html",
        {
            "audits": Stocktake.objects.defer("snapshot", "pdf", "baseline").order_by(
                Case(When(closed__isnull=True, then=Value(0)), default=Value(1), output_field=IntegerField()), "-pk"
            ),
            "draft_title": request.POST.get("title", "") if error else "",
            "draft_note": request.POST.get("note", "") if error else "",
            "draft_all": bool(error and request.POST.get("all")),
            "draft_places": request.POST.getlist("places") if error else [],
            "places": Place.objects.defer("photo").order_by("name", "pk"),
            "error": error,
        },
        status=409 if error else 200,
    )


@manager_only
@require_http_methods(["GET", "POST"])
def detail(request, pk):
    audit, report, digest = preview(request.user.pk, pk)
    error = None
    manual = None
    selected = request.GET.get("place", "")
    if selected and selected not in audit.scope:
        return HttpResponseBadRequest("Место вне области сверки.")
    if request.method == "POST":
        if audit.closed:
            return redirect("stocktake", pk=pk)
        try:
            data = unpack(request.POST.get("ticket", ""), request.user)
            if (
                data.get("step") != "count"
                or data.get("audit") != pk
                or data.get("place") != selected
            ):
                raise PermissionDenied
            operation = request.POST.get("operation")
            code = parse_label(request.POST.get("code", ""))
            if operation == "scan" and code and code[0] == "place":
                if str(code[1]) not in audit.scope:
                    raise Conflict("Это место вне области сверки.")
                return redirect(inspection_url(pk, code[1]))
            if not selected:
                raise Conflict("Сначала выберите или сканируйте место.")
            method = data.get("method")
            if operation == "lookup" and not method:
                raw_number = request.POST.get("number", "").strip().upper()
                public = public_number(raw_number)
                match = re.fullmatch(
                    r"П-([1-9][0-9]{0,17})",
                    raw_number,
                )
                active = Item.objects.filter(archived=False)
                item = None
                if public is not None:
                    item = active.filter(public_number=public).first()
                elif match:
                    item = active.filter(pk=int(match[1])).first()
                if not item:
                    raise Conflict(
                        "Введите полный номер действующего экземпляра, например 4287510042."
                    )
                manual = {
                    "item": item,
                    "ticket": form_ticket(
                        request,
                        audit,
                        selected,
                        method="manual",
                        item=item.pk,
                        version=item.version,
                    ),
                }
            else:
                if operation == "scan" and not method and code and code[0] == "item":
                    item_id, method = code[1], "qr"
                elif operation == "confirm" and method in ("manual", "missing"):
                    item_id = data["item"]
                else:
                    raise Conflict("Сканируйте метку предмета или места этой сверки.")
                observe(
                    request.user.pk,
                    pk,
                    item_id,
                    int(selected),
                    method,
                    data["key"],
                    request.POST.get("note", "").strip(),
                    data.get("version"),
                )
                return redirect(inspection_url(pk, selected))
        except Conflict as exc:
            error = str(exc)
    rows = []
    for row in report["rows"]:
        if str(row["place"]) == selected and row["status"] != "Выбыл при проверке":
            rows.append(
                {
                    **row,
                    "ticket": form_ticket(
                        request,
                        audit,
                        selected,
                        method="missing",
                        item=row["item"],
                        version=row["version"],
                    ),
                }
            )
    # Presentation only: departed placements are not part of the active workload.
    counts = report["counts"]
    expected = sum(counts.values()) - counts.get(DEPARTED, 0)
    settled = sum(counts.get(status, 0) for status in (PRESENT, MISSING, ELSEWHERE))
    progress = {"expected": expected, "settled": settled,
                "remaining": counts.get(UNCHECKED, 0) + counts.get(REVIEW, 0),
                "percent": round(100 * settled / expected) if expected else 0}
    return render(
        request,
        "inventory/stocktake.html",
        {
            "audit": audit,
            "report": report,
            "digest": digest,
            "selected": selected,
            "selected_label": audit.scope.get(selected, ""),
            "progress": progress,
            "rows": rows,
            "manual": manual,
            "error": error,
            "ticket": form_ticket(request, audit, selected),
        },
        status=409 if error else 200,
    )


@manager_only
@require_POST
def correction(request, pk, observation):
    try:
        event = correct_observation(
            request.user.pk,
            pk,
            observation,
            unattended=request.POST.get("unattended") == "yes",
        )
    except Conflict as exc:
        return render(
            request,
            "inventory/conflict.html",
            {"message": str(exc), "audit_id": pk},
            status=409,
        )
    if hasattr(event, "report"):
        return redirect("incident", pk=event.report.pk)
    return redirect("stocktake", pk=pk)


@manager_only
@require_http_methods(["GET", "POST"])
def summary(request, pk):
    error = None
    if request.method == "POST":
        try:
            close_stocktake(
                request.user.pk,
                pk,
                request.POST.get("digest", ""),
                request.POST.get("partial") == "yes",
            )
            return redirect("stocktake", pk=pk)
        except Conflict as exc:
            error = str(exc)
    audit, report, digest = preview(request.user.pk, pk)
    return render(
        request,
        "inventory/stocktake_summary.html",
        {"audit": audit, "report": report, "digest": digest, "error": error},
        status=409 if error else 200,
    )


@manager_only
@require_GET
def pdf(request, pk):
    audit = get_object_or_404(Stocktake, pk=pk, closed__isnull=False)
    if audit.pdf is None:
        document = render_to_string(
            "inventory/stocktake_pdf.html", {"report": audit.snapshot}
        )
        try:
            content = HTML(string=document).write_pdf()
        except Exception:
            return HttpResponse("Снимок сохранён. Повторите загрузку PDF.", status=503)
        Stocktake.objects.filter(pk=pk, pdf__isnull=True).update(pdf=content)
        audit.refresh_from_db(fields=["pdf"])
    response = HttpResponse(bytes(audit.pdf), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="stocktake-{pk}.pdf"'
    return response
