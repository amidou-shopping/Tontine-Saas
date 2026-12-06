"""URLs de paiement, montées sous `/api/` (sans slash final)."""

from django.urls import path

from apps.payments import views

app_name = "payments"

urlpatterns = [
    path(
        "member/tontines/<uuid:tontine_id>/payer",
        views.payer_cotisation,
        name="payer_cotisation",
    ),
    path(
        "member/devenir-admin/tarif",
        views.tarif_passage_admin,
        name="tarif_passage_admin",
    ),
    path("member/devenir-admin", views.devenir_admin, name="devenir_admin"),
    path(
        "member/devenir-admin/confirmer",
        views.confirmer_devenir_admin,
        name="confirmer_devenir_admin",
    ),
    path(
        "payments/webhook/<str:provider>",
        views.webhook,
        name="webhook",
    ),
]
