"""URLs des tontines.

Montées sous `/api/` (voir `config/urls.py`) pour exposer exactement
`/api/tontines` et `/api/tontines/...`, sans slash final.
"""

from django.urls import path

from apps.tontines import views

app_name = "tontines"

urlpatterns = [
    path("tontines", views.collection, name="collection"),
    path(
        "tontines/admin/mes-tontines",
        views.mes_tontines,
        name="mes_tontines",
    ),
    path("tontines/rejoindre-par-code", views.rejoindre_par_code, name="rejoindre_par_code"),
    path(
        "tontines/demandes/<uuid:demande_id>",
        views.lire_demande,
        name="lire_demande",
    ),
    path(
        "tontines/demandes/<uuid:demande_id>/accepter",
        views.accepter_demande,
        name="accepter_demande",
    ),
    path(
        "tontines/demandes/<uuid:demande_id>/refuser",
        views.refuser_demande,
        name="refuser_demande",
    ),
    path(
        "tontines/<uuid:tontine_id>/rejoindre",
        views.rejoindre,
        name="rejoindre",
    ),
    path(
        "tontines/<uuid:tontine_id>/demandes",
        views.lister_demandes,
        name="lister_demandes",
    ),
    path(
        "tontines/<uuid:tontine_id>/membres/<uuid:user_id>/exclure",
        views.exclure_membre,
        name="exclure_membre",
    ),
    path(
        "tontines/<uuid:tontine_id>/demarrer",
        views.demarrer,
        name="demarrer",
    ),
    path(
        "tontines/<uuid:tontine_id>/ajouter-membre",
        views.ajouter_membre,
        name="ajouter_membre",
    ),
    path(
        "tontines/<uuid:tontine_id>/membres-recherchables",
        views.rechercher_membres,
        name="rechercher_membres",
    ),
]
