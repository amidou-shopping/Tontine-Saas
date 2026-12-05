"""Routes transverses montées sous /api/."""

from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("health", views.sante, name="sante"),
]
