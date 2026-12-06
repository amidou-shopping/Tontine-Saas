"""URLs du back-office, montées sous `/api/` (sans slash final)."""

from django.urls import path

from apps.backoffice import views

app_name = "backoffice"

urlpatterns = [
    path("admin/dashboard", views.dashboard, name="dashboard"),
    path(
        "admin/dashboard/revenue-timeseries",
        views.revenue_timeseries,
        name="revenue_timeseries",
    ),
    path("admin/users", views.users, name="users"),
    path(
        "admin/users/<uuid:user_id>/block",
        views.block_user,
        name="block_user",
    ),
    path(
        "admin/users/<uuid:user_id>/unblock",
        views.unblock_user,
        name="unblock_user",
    ),
    path("admin/tontines", views.tontines, name="tontines"),
    path(
        "admin/tontines/<uuid:tontine_id>/avertir-suppression",
        views.avertir_suppression,
        name="avertir_suppression",
    ),
    # Alias appelé par le frontend existant.
    path(
        "admin/tontines/<uuid:tontine_id>/avertir",
        views.avertir_suppression,
        name="avertir",
    ),
    path(
        "admin/tontines/<uuid:tontine_id>/supprimer",
        views.supprimer_tontine,
        name="supprimer_tontine",
    ),
    path("admin/audit", views.audit, name="audit"),
]
