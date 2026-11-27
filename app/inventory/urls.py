from django.urls import path
from . import (
    catalog,
    batches,
    deletion,
    extras,
    notice_views,
    problem_views,
    stocktake_views,
    transfer_views,
    views,
)

urlpatterns = [
    path("q/catalog/<str:pk>/", views.external, name="external_catalog"),
    path("workspace/", views.search, name="workspace"),
    path("workspace/favorites/", extras.favorites, name="favorites"),
    path("directory/items/delete/", deletion.review, name="delete_items"),
    path("directory/items/batch/", batches.create, name="batch_create"),
    path("directory/items/import/", batches.import_items, name="batch_import"),
    path("labels/batch/<uuid:key>/", batches.print_batch, name="batch_labels"),
    path("workspace/recent/", views.recent_items, name="recent_items"),
    path("overview/", views.overview, name="overview"),
    path("my-items/", views.mine, name="mine"),
    path("scanner/", views.scanner, name="scanner"),
    path("scanner/photo/", views.scan_photo, name="scan_photo"),
    path("items/<int:pk>/", views.item_view, name="item"),
    path("items/<int:pk>/photo/", views.picture, name="picture"),
    path("items/<int:pk>/thumbnail/", views.thumbnail, name="thumbnail"),
    path("items/<int:pk>/action/", views.prepare, name="prepare"),
    path("places/<int:pk>/photo/", views.picture, {"entity": "place"}, name="place_photo"),
    path("places/<int:pk>/", views.place_view, name="place"),
    path("movement/confirm/", views.confirmation, name="confirmation"),
    path("movement/<uuid:key>/", views.receipt, name="receipt"),
    path("directory/", catalog.directory, name="directory"),
    path("directory/rules/", catalog.bulk_rules, name="bulk_rules"),
    path("in-use/", views.in_use, name="in_use"),
    path("journal/", views.journal, name="journal"),
]
for entity in ("category", "place", "item"):
    urlpatterns.extend(
        [
            path(
                f"directory/{entity}/new/",
                catalog.edit,
                {"entity": entity},
                name="new_" + entity,
            ),
            path(
                f"directory/{entity}/<int:pk>/",
                catalog.edit,
                {"entity": entity},
                name="edit_" + entity,
            ),
        ]
    )
for entity in ("place", "item"):
    urlpatterns.extend(
        [
            path(f"q/{entity}/<int:pk>/", views.external, name="external_" + entity),
            path(
                f"labels/{entity}/<int:pk>/",
                views.label,
                {"entity": entity},
                name="label_" + entity,
            ),
            path(
                f"labels/{entity}/<int:pk>/qr.svg",
                views.label,
                {"entity": entity, "image": True},
                name="label_svg_" + entity,
            ),
        ]
    )


urlpatterns += [
    path("transfers/", transfer_views.inbox, name="transfers"),
    path("transfers/new/", transfer_views.start, name="transfer_start"),
    path("transfers/<uuid:pk>/", transfer_views.detail, name="transfer"),
]
for action in ("heartbeat", "cancel", "status"):
    urlpatterns.append(
        path(
            f"transfers/<uuid:pk>/{action}/",
            transfer_views.signal,
            {"action": action},
            name="transfer_" + action,
        )
    )

urlpatterns += [
    path("problems/", problem_views.problems, name="problems"),
    path("archive/", problem_views.archive, name="archive"),
    path("problems/<int:pk>/", problem_views.incident, name="incident"),
    path("problems/<int:pk>/read/", problem_views.read_issue, name="read_issue"),
    path(
        "items/<int:pk>/problem/<slug:action>/",
        problem_views.problem_action,
        name="problem_action",
    ),
    path("notices/", notice_views.notices, name="notices"),
    path("notices/state/", notice_views.notice_state, name="notice_state"),
    path("people/<int:pk>/notices/", notice_views.send, name="send_notice"),
    path("notices/<int:pk>/ack/", notice_views.acknowledge, name="acknowledge"),
    path("notices/<int:pk>/release/", notice_views.release, name="release_notice"),
]


urlpatterns += [
    path("stocktakes/", stocktake_views.index, name="stocktakes"),
    path("stocktakes/<int:pk>/", stocktake_views.detail, name="stocktake"),
    path(
        "stocktakes/<int:pk>/summary/",
        stocktake_views.summary,
        name="stocktake_summary",
    ),
    path(
        "stocktakes/<int:pk>/observations/<int:observation>/correct/",
        stocktake_views.correction,
        name="stocktake_correct",
    ),
    path("stocktakes/<int:pk>/report.pdf", stocktake_views.pdf, name="stocktake_pdf"),
]
