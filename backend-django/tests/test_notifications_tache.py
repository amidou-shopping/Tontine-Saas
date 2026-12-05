"""Tâche de rappel quotidienne (8 h) et commande de repli.

La tâche Celery réutilise la fonction métier idempotente de la phase 6 : un
rappel « veille / jour / retard » déjà créé ne doit jamais être dupliqué, même
si le planificateur relance la tâche.
"""

import io
import secrets
from datetime import datetime, timedelta, timezone

import pytest
from django.conf import settings
from django.core.management import call_command
from freezegun import freeze_time

from apps.accounts.models import Role
from apps.notifications.models import Notification
from apps.notifications.tasks import (
    verifier_echeances_et_relancer as tache_rappels,
)
from apps.tontines.models import (
    JourSemaine,
    Tontine,
    TontineFrequency,
    TontineMember,
    TontineStatus,
)

pytestmark = pytest.mark.django_db

MAINTENANT = datetime(2026, 6, 15, 8, 0, tzinfo=timezone.utc)


def _tontine(createur, membres, date_debut):
    tontine = Tontine.objects.create(
        nom=f"Tontine {secrets.token_hex(4)}",
        montant_cotisation=10000,
        frequence=TontineFrequency.HEBDOMADAIRE,
        jour_cotisation=JourSemaine.LUNDI,
        nombre_max_membres=max(len(membres), 2),
        statut=TontineStatus.ACTIVE,
        date_debut=date_debut,
        code_invitation=secrets.token_hex(6).upper(),
        createur=createur,
    )
    for index, utilisateur in enumerate(membres, start=1):
        TontineMember.objects.create(
            tontine=tontine,
            user=utilisateur,
            ordre_passage=index,
        )
    return tontine


def test_tache_celery_idempotente_pour_la_veille(creer_utilisateur):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()
    _tontine(createur, [membre], MAINTENANT + timedelta(days=1))

    with freeze_time(MAINTENANT):
        tache_rappels()
        tache_rappels()

    assert Notification.objects.filter(titre="Cotisation demain").count() == 1
    assert Notification.objects.filter(user=membre).count() == 1


def test_tache_nommee_et_planifiee_a_8h_utc():
    assert tache_rappels.name == "notifications.verifier_echeances_et_relancer"

    tache = settings.CELERY_BEAT_SCHEDULE["rappels-cotisations-8h"]
    assert tache["task"] == "notifications.verifier_echeances_et_relancer"
    assert tache["schedule"].hour == {8}
    assert tache["schedule"].minute == {0}
    assert settings.CELERY_TIMEZONE == "UTC"


def test_commande_de_repli_envoie_le_rappel_du_jour(creer_utilisateur):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()
    _tontine(createur, [membre], MAINTENANT)

    sortie = io.StringIO()
    with freeze_time(MAINTENANT):
        call_command("verifier_echeances", stdout=sortie)

    assert "1 rappel(s) traité(s)." in sortie.getvalue()
    assert Notification.objects.filter(
        titre="Cotisation aujourd’hui", user=membre
    ).count() == 1
