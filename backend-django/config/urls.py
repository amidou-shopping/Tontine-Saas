"""Routage racine du backend Django."""

from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.permissions import AllowAny

from django.conf import settings

urlpatterns = [
    path("api/auth/", include("apps.accounts.urls")),
    path("api/", include("apps.member.urls")),
    path("api/", include("apps.tontines.urls")),
    path("api/", include("apps.payments.urls")),
    path("api/", include("apps.subscriptions.urls")),
    path("api/", include("apps.backoffice.urls")),
    path("api/", include("apps.core.urls")),
]

if settings.API_DOCS_ENABLED:
    urlpatterns += [
        path(
            "api/schema",
            SpectacularAPIView.as_view(permission_classes=[AllowAny]),
            name="schema",
        ),
        path(
            "api/docs",
            SpectacularSwaggerView.as_view(url_name="schema"),
            name="docs",
        ),
    ]

handler404 = "apps.core.views.not_found"
handler500 = "apps.core.views.server_error"
