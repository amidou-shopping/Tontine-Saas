"""URLs de l'espace membre, montées sous `/api/` (sans slash final)."""

from django.urls import path

from apps.member import views

app_name = "member"

urlpatterns = [
    path("member/profil", views.profil, name="profil"),
    path("member/tontines", views.mes_tontines, name="mes_tontines"),
    path(
        "member/tontines/<uuid:tontine_id>",
        views.detail_tontine,
        name="detail_tontine",
    ),
    path(
        "member/transactions",
        views.mes_transactions,
        name="mes_transactions",
    ),
    # Alias demandé par le cahier des charges : même réponse.
    path("transactions", views.mes_transactions, name="transactions"),
    path("member/demandes", views.mes_demandes, name="mes_demandes"),
    path(
        "member/notifications",
        views.mes_notifications,
        name="mes_notifications",
    ),
    path(
        "member/notifications/<uuid:notification_id>/lu",
        views.marquer_notification_lue,
        name="marquer_notification_lue",
    ),
    path(
        "member/support-contacts",
        views.support_contacts,
        name="support_contacts",
    ),
    path(
        "member/cotisations-dues",
        views.cotisations_dues,
        name="cotisations_dues",
    ),
]
