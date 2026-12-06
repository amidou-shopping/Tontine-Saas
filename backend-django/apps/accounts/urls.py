"""URLs d'authentification, montées sous `/api/auth/` (sans slash final)."""

from django.urls import path

from apps.accounts import views

app_name = "accounts"

urlpatterns = [
    path("register", views.inscription, name="inscription"),
    path("verify-otp", views.verifier_code_otp, name="verifier_otp"),
    path("resend-otp", views.renvoyer_code_otp, name="renvoyer_otp"),
    path("login", views.connexion, name="connexion"),
    path("logout", views.deconnexion, name="deconnexion"),
    path("csrf", views.jeton_csrf, name="jeton_csrf"),
    path("2fa/setup", views.preparer_2fa, name="preparer_2fa"),
    path("2fa/confirm", views.confirmer_2fa, name="confirmer_2fa"),
    path("2fa/disable", views.desactiver_2fa, name="desactiver_2fa"),
]
