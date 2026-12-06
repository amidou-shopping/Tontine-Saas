"""Équivalent pytest de `backend/test/dates.util.spec.ts`.

Toutes les dates sont manipulées en UTC, sans dépendance au fuseau local.
"""

from datetime import datetime, timezone

import pytest

from apps.core.dates import (
    date_du_tour,
    demain_utc,
    libelle_jour,
    minuit_utc,
    prochain_jour,
    semaine_suivante,
)

MERCREDI = datetime(2026, 1, 7, 14, 37, tzinfo=timezone.utc)


def _iso(valeur: datetime) -> str:
    return valeur.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


# --- prochain_jour -----------------------------------------------------------


def test_prochain_jour_renvoie_minuit_du_jour_demande():
    assert _iso(prochain_jour(MERCREDI, "VENDREDI")) == "2026-01-09T00:00:00Z"


def test_prochain_jour_est_inclusif_a_minuit():
    lundi = datetime(2026, 1, 5, 0, 0, tzinfo=timezone.utc)
    assert _iso(prochain_jour(lundi, "LUNDI")) == "2026-01-05T00:00:00Z"


def test_prochain_jour_passe_a_la_semaine_suivante_si_depasse():
    assert _iso(prochain_jour(MERCREDI, "LUNDI")) == "2026-01-12T00:00:00Z"


def test_prochain_jour_gere_dimanche():
    assert _iso(prochain_jour(MERCREDI, "DIMANCHE")) == "2026-01-11T00:00:00Z"


def test_prochain_jour_rejette_un_jour_invalide():
    with pytest.raises(ValueError):
        prochain_jour(MERCREDI, "LUNDI_ERREUR")


# --- demain_utc / minuit_utc / semaine_suivante ------------------------------


def test_demain_utc_renvoie_minuit_du_lendemain():
    tard = datetime(2026, 1, 7, 23, 45, tzinfo=timezone.utc)
    assert _iso(demain_utc(tard)) == "2026-01-08T00:00:00Z"


def test_minuit_utc_ignore_l_heure():
    tard = datetime(2026, 1, 7, 23, 45, tzinfo=timezone.utc)
    assert _iso(minuit_utc(tard)) == "2026-01-07T00:00:00Z"


def test_semaine_suivante_ajoute_sept_jours():
    lundi = datetime(2026, 1, 5, 0, 0, tzinfo=timezone.utc)
    assert _iso(semaine_suivante(lundi)) == "2026-01-12T00:00:00Z"


# --- date_du_tour / libelle_jour --------------------------------------------


def test_date_du_tour_1_correspond_a_la_date_de_debut():
    debut = datetime(2026, 1, 5, 0, 0, tzinfo=timezone.utc)
    assert _iso(date_du_tour(debut, 1)) == "2026-01-05T00:00:00Z"


def test_date_du_tour_n_ajoute_n_moins_une_semaines():
    debut = datetime(2026, 1, 5, 0, 0, tzinfo=timezone.utc)
    assert _iso(date_du_tour(debut, 3)) == "2026-01-19T00:00:00Z"


def test_date_du_tour_rejette_un_numero_invalide():
    debut = datetime(2026, 1, 5, 0, 0, tzinfo=timezone.utc)
    with pytest.raises(ValueError):
        date_du_tour(debut, 0)


def test_libelle_jour_renvoie_le_nom_francais_en_minuscule():
    assert libelle_jour("MERCREDI") == "mercredi"
