"""URLs des abonnements, montées sous `/api/` (sans slash final)."""

from django.urls import path

from apps.subscriptions import views

app_name = "subscriptions"

urlpatterns = [
    path("subscriptions", views.abonnement, name="abonnement"),
    path("subscriptions/plans", views.plans, name="plans"),
    path(
        "subscriptions/changer-plan",
        views.changer_plan,
        name="changer_plan",
    ),
    path("subscriptions/renouveler", views.renouveler, name="renouveler"),
    path("subscriptions/annuler", views.annuler, name="annuler"),
]
