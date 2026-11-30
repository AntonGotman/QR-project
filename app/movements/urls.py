from django.urls import path, re_path, register_converter

from catalog.labels import PUBLIC_NUMBER

from . import inspection_views, intake_views, loss_views, return_views, views


class PublicNumberConverter:
    regex = PUBLIC_NUMBER

    def to_python(self, value):
        return value

    def to_url(self, value):
        return value


register_converter(PublicNumberConverter, "public_number")

urlpatterns = [
    re_path(rf"^items/(?P<number>{PUBLIC_NUMBER})/take/$", views.take, name="take_instance"),
    path("my-items/", views.my_items, name="my_items"),
    path("intake/", intake_views.intake_scan, name="intake_scan"),
    path("intake/<public_number:number>/<uuid:key>/", intake_views.intake_confirmation, name="intake_confirmation"),
    path("inspection/<public_number:number>/finish/", inspection_views.inspection_result, name="inspection_result"),
    path("my-items/<public_number:number>/loss/", loss_views.loss_confirmation, name="loss_confirmation"),
    path("my-items/<public_number:number>/loss/confirm/", loss_views.confirm_loss, name="confirm_loss"),
    path("my-items/<public_number:number>/return/", return_views.start_return, name="start_return"),
    path("my-items/<public_number:number>/return/<uuid:key>/", return_views.return_scan, name="return_scan"),
    path(
        "my-items/<public_number:number>/return/<uuid:key>/confirm/",
        return_views.confirm_return, name="confirm_return",
    ),
]
