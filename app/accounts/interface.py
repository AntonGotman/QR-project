from django.urls import reverse

from .access import VIEW_INSTANCE, profile_for
from .models import AccessProfile


ITEM_PAGES = {
    "instance_card", "place_register", "take_instance", "catalog_instance", "catalog_place",
    "categories", "edit_category", "create_instance", "create_place", "initial_placement", "print_label", "edit_instance", "edit_place",
}
RETURN_PAGES = {"return_scan", "confirm_return", "start_return"}
PROFILE_PAGES = {"profile", "edit_profile", "preferences", "request_email_change", "edit_password", "user_guide"}
USER_PAGES = {"users", "user_profile", "edit_user", "admin_email_change", "approval_queue"}
APPEAL_PAGES = {"appeals", "create_appeal", "appeal_detail", "resolve_appeal"}
DESK_PAGES = {
    "inspection_desk": "Стол администратора",
    "register_inspection_desk": "Регистрация стола",
    "intake_scan": "Принять предмет на стол",
    "intake_confirmation": "Подтвердить приём",
    "inspection_result": "Завершить проверку",
}


def navigation(request):
    user = getattr(request, "user", None)
    if user is None:
        return {}
    account = profile_for(user)
    if not account or not account.is_approved:
        return {}
    administrator = account.role == AccessProfile.Role.ADMINISTRATOR
    if not administrator and not user.has_perm(VIEW_INSTANCE):
        return {}

    current = request.resolver_match.url_name if request.resolver_match else ""
    catalog_route = "catalog" if administrator else "employee_catalog"
    work = [
        ("Сканер", "scanner", "scan", {"scanner"}),
        ("Каталог", catalog_route, "catalog", ITEM_PAGES | {catalog_route}),
        ("Мои предметы", "my_items", "box", RETURN_PAGES | {"my_items", "loss_confirmation"}),
    ]
    management = [
        ("Пользователи", "users", "users", USER_PAGES),
        ("Стол администратора", "inspection_desk", "desk", DESK_PAGES),
        ("Обращения", "appeals", "messages", APPEAL_PAGES),
    ] if administrator else []
    return {
        "shell_account": account,
        "shell_profile_active": current in PROFILE_PAGES,
        "shell_admin": administrator,
        "shell_work": nav_links(work, current),
        "shell_management": nav_links(management, current),
        "shell_crumbs": breadcrumbs(current, catalog_route, request.resolver_match.kwargs if request.resolver_match else {}),
    }


def nav_links(records, current):
    return [(label, reverse(name), glyph, current in active) for label, name, glyph, active in records]


def breadcrumbs(current, catalog_route, kwargs):
    workspace = ("Рабочее пространство", "")
    admin = ("Админ-панель", "")
    catalog = ("Каталог", reverse(catalog_route))
    profile = ("Мой профиль", reverse("profile"))
    users = ("Пользователи", reverse("users"))
    appeals = ("Обращения", reverse("appeals"))
    if current in {catalog_route, "work"}:
        return [workspace, ("Каталог", "")]
    if current in ITEM_PAGES:
        label = {
            "categories": "Категории", "edit_category": "Изменить категорию",
            "edit_instance": "Редактирование предмета", "edit_place": "Редактирование места",
            "print_label": "Печать этикетки",
            "place_register": "Ведомость места", "catalog_place": "Ведомость места",
            "create_place": "Новое место", "create_instance": "Добавить предмет", "initial_placement": "Первичное размещение",
        }.get(current, "Карточка предмета")
        return [workspace, catalog, (label, "")]
    if current == "my_items":
        return [workspace, ("Мои предметы", "")]
    if current in RETURN_PAGES:
        return [workspace, ("Мои предметы", reverse("my_items")), ("Возврат предмета", "")]
    if current in {"edit_profile", "preferences", "request_email_change", "edit_password"}:
        name = {"edit_profile": "Настройки профиля", "preferences": "Общие настройки",
                "request_email_change": "Смена почты", "edit_password": "Смена пароля"}[current]
        return [profile, (name, "")]
    if current == "user_guide":
        return [profile, ("Общие настройки", reverse("preferences")), ("Документация", "")]
    if current in DESK_PAGES:
        crumbs = [admin]
        if current != "inspection_desk":
            crumbs.append((DESK_PAGES["inspection_desk"], reverse("inspection_desk")))
        return [*crumbs, (DESK_PAGES[current], "")]
    if current in USER_PAGES:
        if current == "users":
            return [admin, ("Пользователи", "")]
        if current == "approval_queue":
            return [admin, users, ("Заявки сотрудников", "")]
        if current == "user_profile":
            return [admin, users, ("Профиль пользователя", "")]
        return [admin, users, ("Профиль пользователя", reverse("user_profile", args=[kwargs["profile_id"]])),
                ("Редактирование пользователя" if current == "edit_user" else "Смена почты", "")]
    if current in APPEAL_PAGES:
        group = admin if catalog_route == "catalog" else workspace
        if current == "appeals":
            return [group, ("Обращения", "")]
        return [group, appeals, ("Новое обращение" if current == "create_appeal" else "Обращение", "")]
    return []
