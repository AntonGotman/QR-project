from django.urls import path
from . import catalog, transfer_views, views

urlpatterns = [
    path("workspace/", views.search, name="workspace"),
    path("my-items/", views.mine, name="mine"),
    path("scanner/", views.scanner, name="scanner"),
    path("items/<int:pk>/", views.item_view, name="item"),
    path("items/<int:pk>/photo/", views.picture, name="picture"),
    path("items/<int:pk>/action/", views.prepare, name="prepare"),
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
